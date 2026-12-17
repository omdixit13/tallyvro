import hashlib
import json
import re
from datetime import date, datetime
from io import BytesIO
from pathlib import PurePosixPath
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .auth import current_user, require_merchant
from .config import DATA_DIR, TIMEZONE
from .db import all_rows, engine, one, q
from .jobs import enqueue
from .openai_provider import OpenAIProvider, ProviderError

router = APIRouter(prefix="/merchants/{merchant_id}/documents", tags=["documents"])
MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 50
MAX_CHARS = 160_000
CHUNK_CHARS = 1400
LOCAL_TZ = ZoneInfo(TIMEZONE)
FORMATS = {
    "txt": {"text/plain"},
    "md": {"text/markdown", "text/plain", "text/x-markdown"},
    "pdf": {"application/pdf"},
}
DEMO_TITLE = "Fictional demo payout policy"
DEMO_POLICY = b"""# Fictional demo payout policy

SYNTHETIC DEMO. This fictional policy accompanies sample data and has no real merchant applicability.

## Fees and fee evidence

The fictional provider policy permits processing fees to be represented as signed provider balance movements. A fee that was applied appears as a separate FEE event in the provider ledger.

## Payout investigation

Compare the signed capture, refund, fee and adjustment events assigned to the payout against the explicitly referenced bank credit. Keep any remaining difference unexplained until supporting transaction records arrive.
"""
PUBLIC_FIELDS = """d.id,d.job_id,d.title,d.version,d.source_type,d.original_name,d.sha256,d.effective_from,
    CASE WHEN d.status='QUEUED' AND j.state='FAILED' THEN 'FAILED' ELSE d.status END AS status,
    COALESCE(d.error,j.error_message) AS error,d.embedding_status,d.created_at"""
ELIGIBLE_DOCUMENTS = """WITH available_versions AS (
    SELECT d.*,row_number() OVER(PARTITION BY d.title,d.source_type ORDER BY d.effective_from DESC,d.version DESC) AS choice
    FROM document_versions d WHERE d.merchant_id=:merchant AND d.effective_from<=:as_of AND d.status='INDEXED'
      AND (d.source_type='USER_PROVIDED' OR :source='SYNTHETIC_DEMO')
)"""


class Document(BaseModel):
    id: int
    job_id: int | None
    title: str
    version: int
    source_type: str
    original_name: str
    sha256: str
    effective_from: date
    status: str
    error: str | None
    embedding_status: str
    created_at: datetime


class DocumentList(BaseModel):
    items: list[Document]
    ai_available: bool


class DocumentJob(BaseModel):
    id: int
    state: str
    attempts: int
    processed: int
    total: int | None


class UploadResult(BaseModel):
    document: Document
    job: DocumentJob


class Passage(BaseModel):
    id: int
    document_version_id: int
    title: str
    version: int
    source_type: str
    locator: str
    text: str
    sha256: str


class Citation(BaseModel):
    chunk_id: int
    document_version_id: int
    title: str
    locator: str
    excerpt: str
    source_type: str
    url: str
    score: float
    retrieval: str


class SearchResult(BaseModel):
    items: list[Citation]
    ai_available: bool


class DocumentInputError(ValueError):
    pass


def document_result(conn, merchant_id, version_id):
    doc = one(conn, f"""SELECT {PUBLIC_FIELDS} FROM document_versions d LEFT JOIN jobs j ON j.id=d.job_id
        WHERE d.id=:id AND d.merchant_id=:merchant""", id=version_id, merchant=merchant_id)
    if doc is None:
        raise HTTPException(404, "Document version not found.")
    return doc


def storage_file(storage_key):
    return DATA_DIR / "documents" / f"{storage_key}.bin"


def save_version(conn, merchant_id, user_id, title, filename, fmt, effective_from, content, source, written):
    # Serialize title version allocation with the same merchant row used by other writes.
    q(conn, "SELECT id FROM merchants WHERE id=:merchant FOR UPDATE", merchant=merchant_id)
    digest = hashlib.sha256(content).hexdigest()
    args = dict(merchant=merchant_id, title=title, from_date=effective_from, sha=digest, source=source)
    existing = one(conn, """SELECT id,job_id FROM document_versions WHERE merchant_id=:merchant AND title=:title
        AND effective_from=:from_date AND sha256=:sha AND source_type=:source""", **args)
    if existing:
        return existing["id"], existing["job_id"]
    key = uuid4()
    path = storage_file(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        written.append(path)
        output.write(content)
    version_id = q(conn, """INSERT INTO document_versions
        (merchant_id,uploaded_by,title,version,original_name,storage_key,format,sha256,source_type,effective_from)
        SELECT :merchant,:user,CAST(:title AS varchar(160)),COALESCE(MAX(version),0)+1,:name,:storage,:format,:sha,:source,:from_date
        FROM document_versions WHERE merchant_id=:merchant AND title=:title RETURNING id""",
        **args, user=user_id, name=filename, storage=key, format=fmt).scalar_one()
    job = enqueue(conn, merchant_id, "DOCUMENT", {"document_version_id": version_id, "merchant_id": merchant_id})
    q(conn, "UPDATE document_versions SET job_id=:job WHERE id=:id", id=version_id, job=job["id"])
    return version_id, job["id"]


def seed_demo_policy(conn, merchant_id, user_id, pending_files=None):
    version_id, _ = save_version(conn, merchant_id, user_id, DEMO_TITLE, "fictional-demo-policy.md", "md",
                                 date(2000, 1, 1), DEMO_POLICY, "FICTIONAL_DEMO_POLICY",
                                 pending_files if pending_files is not None else [])
    return version_id


def extract_sections(content, fmt):
    if fmt == "pdf":
        if not content.startswith(b"%PDF-"):
            raise DocumentInputError("The file lacks a PDF header.")
        try:
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted:
                raise DocumentInputError("Encrypted PDF files are unsupported.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentInputError(f"PDF files are limited to {MAX_PAGES} pages.")
            sections = []
            extracted_chars = 0
            for index, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ""
                extracted_chars += len(text)
                if extracted_chars > MAX_CHARS:
                    raise DocumentInputError("The extracted document is too long.")
                sections.append((f"Page {index}", text))
        except (PyPdfError, ValueError, TypeError, RecursionError, OverflowError) as exc:
            if isinstance(exc, DocumentInputError):
                raise
            raise DocumentInputError("The PDF is malformed or the text could not be extracted.") from exc
        return sections
    try:
        text = content.decode("utf-8-sig")
    except UnicodeError as exc:
        raise DocumentInputError("Text and Markdown must use UTF-8 encoding.") from exc
    if "\x00" in text or len(text) > MAX_CHARS:
        raise DocumentInputError("The document is too long or contains binary data.")
    sections = []
    locator, lines = "Document", []
    for line in text.splitlines():
        heading = re.match(r"^#{1,6}\s+(.+)$", line) if fmt == "md" else None
        if heading:
            sections.append((locator, "\n".join(lines)))
            locator, lines = heading[1][:150], [line]
        else:
            lines.append(line)
    sections.append((locator, "\n".join(lines)))
    return sections


def split_chunks(content, fmt):
    chunks = []
    for locator, section in extract_sections(content, fmt):
        rest = section.replace("\x00", " ").strip()
        part = 1
        while rest:
            split = len(rest)
            if split > CHUNK_CHARS:
                # Retain paragraph boundaries whenever a reasonable one fits.
                split = rest.rfind("\n\n", CHUNK_CHARS // 2, CHUNK_CHARS)
                if split < 0:
                    split = rest.rfind(" ", CHUNK_CHARS // 2, CHUNK_CHARS)
                if split < 0:
                    split = CHUNK_CHARS
            label = locator if part == 1 else f"{locator} (part {part})"
            chunks.append((label, rest[:split].strip()))
            rest = rest[split:].strip()
            part += 1
    # A Markdown heading alone is technically text, but it is not a passage.
    chunks = [(locator, value) for locator, value in chunks if any(c.isalnum() for c in value)]
    if not chunks:
        message = "No extractable text. OCR for scanned PDFs is unsupported." if fmt == "pdf" else "The document is empty."
        raise DocumentInputError(message)
    return chunks


def vector_installed(conn):
    return bool(q(conn, "SELECT to_regclass('document_embeddings') IS NOT NULL").scalar_one())


def index_embeddings(conn, doc, chunks):
    provider = OpenAIProvider()
    if not provider.available:
        return "DISABLED"
    if not vector_installed(conn) or (doc["source_type"] == "USER_PROVIDED" and not provider.allow_user_documents):
        return "SKIPPED"
    try:
        vectors = provider.embed([chunk["content"] for chunk in chunks])
    except ProviderError:
        return "FAILED"
    for chunk, vector in zip(chunks, vectors, strict=True):
        q(conn, """INSERT INTO document_embeddings(chunk_id,model,embedding)
          VALUES(:id,:model,CAST(:vector AS vector)) ON CONFLICT(chunk_id,model) DO NOTHING""",
          id=chunk["id"], model=provider.embedding_model, vector=json.dumps(vector))
    return "INDEXED"


def index_document(conn, payload):
    doc = one(conn, "SELECT * FROM document_versions WHERE id=:id AND merchant_id=:merchant FOR UPDATE",
              id=payload["document_version_id"], merchant=payload["merchant_id"])
    if not doc:
        return {"status": "FAILED", "error": "Document version missing."}
    if doc["status"] == "INDEXED":
        chunks = all_rows(conn, """SELECT id,content FROM document_chunks
            WHERE document_version_id=:id ORDER BY ordinal""", id=doc["id"])
        status = index_embeddings(conn, doc, chunks)
        q(conn, "UPDATE document_versions SET embedding_status=:state WHERE id=:id", state=status, id=doc["id"])
        if status != "INDEXED":
            return {"status": "FAILED", "error": "Embedding indexing is unavailable. Lexical search remains available."}
        return {"document_version_id": doc["id"], "total_rows": len(chunks), "embedding_status": status}
    try:
        content = storage_file(doc["storage_key"]).read_bytes()
        if len(content) > MAX_BYTES or hashlib.sha256(content).hexdigest() != doc["sha256"]:
            raise DocumentInputError("The original file failed its size or checksum check.")
        chunks = split_chunks(content, doc["format"])
    except (DocumentInputError, FileNotFoundError) as exc:
        error = str(exc) if isinstance(exc, DocumentInputError) else "The original file is unavailable."
        q(conn, "UPDATE document_versions SET status='FAILED',error=:error WHERE id=:id", error=error, id=doc["id"])
        return {"status": "FAILED", "error": error}
    saved_chunks = [one(conn, """INSERT INTO document_chunks(document_version_id,ordinal,locator,content)
         VALUES(:doc,:ordinal,:locator,:content) RETURNING id,content""", doc=doc["id"], ordinal=index,
         locator=locator, content=body) for index, (locator, body) in enumerate(chunks, 1)]
    embedding_status = index_embeddings(conn, doc, saved_chunks)
    q(conn, "UPDATE document_versions SET status='INDEXED',embedding_status=:state,error=NULL WHERE id=:id",
      state=embedding_status, id=doc["id"])
    return {"document_version_id": doc["id"], "total_rows": len(chunks), "embedding_status": embedding_status}


def retrieve(conn, merchant_id, as_of, source_label, terms, provider=None, semantically=True):
    if not terms:
        return []
    args = dict(merchant=merchant_id, as_of=as_of, source=source_label, terms=terms)
    fields = "c.id,c.document_version_id,c.locator,c.content,d.title,d.source_type"
    lexical = all_rows(conn, ELIGIBLE_DOCUMENTS + f"""
       SELECT {fields},ts_rank_cd(c.search_vector,plainto_tsquery('english',:terms)) AS score
       FROM available_versions d JOIN document_chunks c ON c.document_version_id=d.id
       WHERE d.choice=1 AND c.search_vector @@ plainto_tsquery('english',:terms)
       ORDER BY score DESC,c.id LIMIT 4""", **args)
    items = {row["id"]: (row, "lexical") for row in lexical}
    if (semantically and provider and provider.available and vector_installed(conn)
            and (source_label == "SYNTHETIC_DEMO" or provider.allow_user_documents)):
        try:
            vector = json.dumps(provider.embed([terms])[0])
        except ProviderError:
            vector = None
        if vector is not None:
            similar = all_rows(conn, ELIGIBLE_DOCUMENTS + f"""
              SELECT {fields},1-(e.embedding <=> CAST(:vector AS vector)) AS score
              FROM available_versions d JOIN document_chunks c ON c.document_version_id=d.id
              JOIN document_embeddings e ON e.chunk_id=c.id AND e.model=:model
              WHERE d.choice=1 AND (d.source_type='FICTIONAL_DEMO_POLICY' OR :allow_user)
                AND e.embedding <=> CAST(:vector AS vector) < 0.65
              ORDER BY score DESC,c.id LIMIT 4""", **args, vector=vector, model=provider.embedding_model,
              allow_user=provider.allow_user_documents)
            for row in similar:
                items.setdefault(row["id"], (row, "semantic"))
    return [{"chunk_id": row["id"], "document_version_id": row["document_version_id"], "title": row["title"],
             "locator": row["locator"], "excerpt": row["content"], "source_type": row["source_type"],
             "url": (f"/api/v1/merchants/{merchant_id}/documents/{row['document_version_id']}"
                     f"/passages/{row['id']}"), "score": row["score"], "retrieval": method}
            for row, method in list(items.values())[:6]]


@router.get("", response_model=DocumentList)
def list_documents(merchant_id: int, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                   user=Depends(current_user)):
    with engine.connect() as conn:
        require_merchant(conn, merchant_id, user["id"])
        items = all_rows(conn, f"""SELECT {PUBLIC_FIELDS} FROM document_versions d LEFT JOIN jobs j ON j.id=d.job_id
            WHERE d.merchant_id=:merchant ORDER BY d.id DESC LIMIT :limit OFFSET :offset""",
            merchant=merchant_id, limit=limit, offset=offset)
    return {"items": items, "ai_available": OpenAIProvider().available}


@router.post("", status_code=202, response_model=UploadResult)
def upload_document(merchant_id: int, file: UploadFile = File(...), title: str | None = Form(None, max_length=160),
                    effective_from: date | None = Form(None), user=Depends(current_user)):
    name = PurePosixPath((file.filename or "").replace("\\", "/")).name
    fmt = PurePosixPath(name).suffix.lower().lstrip(".")
    mime = (file.content_type or "").partition(";")[0].lower()
    if fmt not in FORMATS or mime not in (FORMATS[fmt] | {"application/octet-stream", ""}):
        raise HTTPException(415, "Use a UTF-8 TXT, Markdown or text-based PDF file.")
    content = file.file.read(MAX_BYTES + 1)
    if not content:
        raise HTTPException(422, "The document is empty.")
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "The document exceeds the 5 MiB size limit.")
    if fmt == "pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(415, "The uploaded content lacks a PDF header.")
    title = (title or PurePosixPath(name).stem[:160]).strip()
    if not (title and len(name) <= 255) or any(ord(c) < 32 for c in title + name):
        raise HTTPException(422, "The title or filename is invalid.")
    written = []
    try:
        with engine.begin() as conn:
            require_merchant(conn, merchant_id, user["id"])
            version_id, job_id = save_version(conn, merchant_id, user["id"], title, name, fmt,
                                              effective_from or datetime.now(LOCAL_TZ).date(), content,
                                              "USER_PROVIDED", written)
            result = {"document": document_result(conn, merchant_id, version_id),
                      "job": one(conn, "SELECT id,state,attempts,processed,total FROM jobs WHERE id=:id", id=job_id)}
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return result


@router.get("/search", response_model=SearchResult)
def search_documents(merchant_id: int, q: str = Query(min_length=2, max_length=160), snapshot_id: int | None = None,
                     user=Depends(current_user)):
    provider = OpenAIProvider()
    with engine.connect() as conn:
        merchant = require_merchant(conn, merchant_id, user["id"])
        as_of = datetime.now(LOCAL_TZ).date()
        source_label = merchant["source_label"]
        if snapshot_id is not None:
            snapshot = one(conn, """SELECT created_at,source_label FROM snapshots
                WHERE id=:id AND merchant_id=:merchant""", id=snapshot_id, merchant=merchant_id)
            if not snapshot:
                raise HTTPException(404, "Snapshot not found.")
            as_of = snapshot["created_at"].astimezone(LOCAL_TZ).date()
            source_label = snapshot["source_label"]
        # Free-text searches stay local by default. The semantic path uses derived policy terms.
        items = retrieve(conn, merchant_id, as_of, source_label, q.strip(), provider, semantically=False)
    return {"items": items, "ai_available": provider.available}


@router.get("/{version_id}", response_model=Document)
def read_document(merchant_id: int, version_id: int, user=Depends(current_user)):
    with engine.connect() as conn:
        require_merchant(conn, merchant_id, user["id"])
        return document_result(conn, merchant_id, version_id)


@router.post("/{version_id}/reindex", status_code=202, response_model=UploadResult)
def reindex_embeddings(merchant_id: int, version_id: int, user=Depends(current_user)):
    provider = OpenAIProvider()
    with engine.begin() as conn:
        require_merchant(conn, merchant_id, user["id"])
        # The job table is locked first by workers. Avoid a job row lock here.
        q(conn, "SELECT id FROM document_versions WHERE id=:id AND merchant_id=:merchant FOR UPDATE",
          id=version_id, merchant=merchant_id)
        doc = document_result(conn, merchant_id, version_id)
        if doc["status"] != "INDEXED":
            raise HTTPException(409, "The document must finish lexical indexing before embedding reindexing.")
        if not (provider.available and vector_installed(conn)):
            raise HTTPException(409, "Configure OpenAI credentials and pgvector to index embeddings.")
        if doc["source_type"] == "USER_PROVIDED" and not provider.allow_user_documents:
            raise HTTPException(409, "Provider processing of user-provided documents is disabled.")
        job = one(conn, "SELECT id,state,attempts,processed,total FROM jobs WHERE id=:id", id=doc["job_id"])
        if job["state"] not in {"QUEUED", "RUNNING"}:
            job = enqueue(conn, merchant_id, "DOCUMENT", {"document_version_id": version_id, "merchant_id": merchant_id})
            q(conn, "UPDATE document_versions SET job_id=:job WHERE id=:id", id=version_id, job=job["id"])
            doc = document_result(conn, merchant_id, version_id)
        return {"document": doc, "job": job}


@router.get("/{version_id}/passages/{chunk_id}", response_model=Passage)
def read_passage(merchant_id: int, version_id: int, chunk_id: int, user=Depends(current_user)):
    with engine.connect() as conn:
        require_merchant(conn, merchant_id, user["id"])
        row = one(conn, """SELECT c.id,c.document_version_id,d.title,d.version,d.source_type,c.locator,
              c.content AS text,d.sha256 FROM document_chunks c JOIN document_versions d ON d.id=c.document_version_id
              WHERE c.id=:chunk AND d.id=:version AND d.merchant_id=:merchant AND d.status='INDEXED'""",
              chunk=chunk_id, version=version_id, merchant=merchant_id)
        if row is None:
            raise HTTPException(404, "Source passage not found.")
    return row
