import csv
import io
import json
import logging
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware

from . import auth, schemas as s
from .config import ALLOWED_ORIGINS
from .db import all_rows, engine, one, q
from .demo import bootstrap_demo, build_demo
from .imports import audit, publish, store_file, submit_import
from .jobs import enqueue
from .rag import router as rag_router
from .reconcile import PAYOUT_FIELDS, RULE_VERSION, create_evidence, payout_evidence, payout_result, source_records

logger = logging.getLogger(__name__)
User = Annotated[dict, Depends(auth.current_user)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=100_000_000)]
Key = Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=120)]
api = APIRouter(prefix="/api/v1")
api.include_router(auth.router)


@asynccontextmanager
async def lifespan(app):
    bootstrap_demo()
    yield
    engine.dispose()


app = FastAPI(title="TALLYVRO", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=list(ALLOWED_ORIGINS), allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type", "Idempotency-Key"],
                   expose_headers=["X-Request-ID"])


def error(request, status, detail, headers=None):
    return JSONResponse({"error": {"code": status, "message": detail, "request_id": request.state.request_id},
                         "detail": detail}, status_code=status, headers=headers)


@app.middleware("http")
async def request_context(request, call_next):
    request.state.request_id = uuid4().hex
    origin = request.headers.get("origin")
    if request.method in {"POST", "PATCH", "PUT", "DELETE"} and origin:
        host = request.headers.get("host")
        allowed = (*ALLOWED_ORIGINS, f"{request.url.scheme}://{host}")
        response = await call_next(request) if origin in allowed else error(request, 403, "Origin is not allowed.")
    else:
        response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(StarletteHTTPException)
def http_error(request, exc):
    return error(request, exc.status_code, exc.detail, exc.headers)


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    issues = [{"location": e["loc"], "message": e["msg"]} for e in exc.errors()]
    response = error(request, 422, "Check the request fields.")
    return JSONResponse({**json.loads(response.body), "issues": issues}, status_code=422)


@app.exception_handler(SQLAlchemyError)
def db_error(request, exc):
    logger.warning("Database error on request %s (%s)", request.state.request_id, type(exc).__name__)
    return error(request, 500, "The database could not complete this request.")


@api.get("/health")
def health():
    return {"status": "ok"}


@api.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            q(conn, "SELECT id FROM users LIMIT 1")
    except SQLAlchemyError:
        raise HTTPException(503, "Database or migrations are unavailable.")
    return {"status": "ready"}


@api.get("/merchants", response_model=list[s.Merchant])
def merchants(user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        return all_rows(conn, """SELECT id,ref,name,source_label FROM merchants WHERE owner_id=:user
                       ORDER BY id LIMIT :limit OFFSET :offset""", user=user["id"], limit=limit, offset=offset)


@api.post("/merchants", response_model=s.Merchant, status_code=201)
def create_merchant(body: s.MerchantCreate, user: User):
    with engine.begin() as conn:
        merchant = one(conn, """INSERT INTO merchants(owner_id,ref,name,source_label)
                       VALUES(:owner,:ref,:name,:label) ON CONFLICT(owner_id,ref) DO NOTHING RETURNING *""",
                       owner=user["id"], ref=body.ref, name=body.name.strip(), label=body.source_label)
        if merchant is None:
            raise HTTPException(409, "Merchant reference already exists.")
        return merchant


@api.get("/merchants/{merchant_id}", response_model=s.Merchant)
def merchant_detail(merchant_id: int, user: User):
    with engine.connect() as conn:
        return auth.require_merchant(conn, merchant_id, user["id"])


@api.patch("/merchants/{merchant_id}", response_model=s.Merchant)
def rename_merchant(merchant_id: int, body: s.MerchantUpdate, user: User):
    with engine.begin() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        return one(conn, "UPDATE merchants SET name=:name WHERE id=:id RETURNING *",
                   id=merchant_id, name=body.name.strip())


@api.post("/merchants/{merchant_id}/demo", response_model=s.DemoResult)
def demo_stage(merchant_id: int, body: s.DemoRequest, user: User):
    pending = []
    try:
        with engine.begin() as conn:
            merchant = auth.require_merchant(conn, merchant_id, user["id"])
            if merchant["source_label"] != "SYNTHETIC_DEMO":
                raise HTTPException(409, "Demo fixtures only apply to the synthetic merchant.")
            return build_demo(conn, merchant, user["id"], body.stage, pending)
    except BaseException:
        for path in pending:
            path.unlink(missing_ok=True)
        raise


@api.get("/merchants/{merchant_id}/imports", response_model=list[s.Import])
def imports_list(merchant_id: int, user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        return all_rows(conn, """SELECT i.*,j.id AS job_id FROM imports i JOIN jobs j
             ON j.merchant_id=i.merchant_id AND j.kind='IMPORT' AND j.payload->>'import_id'=CAST(i.id AS text)
             WHERE i.merchant_id=:merchant ORDER BY i.id DESC LIMIT :limit OFFSET :offset""",
                        merchant=merchant_id, limit=limit, offset=offset)


@api.post("/merchants/{merchant_id}/imports", status_code=202, response_model=s.Import)
def import_file(merchant_id: int, user: User, file: Annotated[UploadFile, File()],
                source: Annotated[s.Source, Form()], schema_version: Annotated[int, Form()] = 1,
                key: Key = None):
    if schema_version != 1:
        raise HTTPException(422, "CSV schema version is unsupported.")
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Select a .csv file.")
    with engine.connect() as conn:
        merchant = auth.require_merchant(conn, merchant_id, user["id"])
        if merchant["source_label"] == "SYNTHETIC_DEMO":
            raise HTTPException(409, "Use a user-provided or test-mode merchant for external files.")
    path, checksum = store_file(file.file)
    try:
        with engine.begin() as conn:
            item, fresh = submit_import(conn, merchant_id, user["id"], source, file.filename, path, checksum, key)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    if not fresh:
        path.unlink(missing_ok=True)
    return item


@api.get("/merchants/{merchant_id}/imports/{import_id}/rows", response_model=list[s.StagedRow])
def import_rows(merchant_id: int, import_id: int, user: User, limit: Limit = 100, offset: Offset = 0,
                errors_only: bool = False):
    with engine.connect() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        if not one(conn, "SELECT id FROM imports WHERE merchant_id=:merchant AND id=:id",
                   merchant=merchant_id, id=import_id):
            raise HTTPException(404, "Import not found.")
        return all_rows(conn, """SELECT * FROM staged_rows WHERE import_id=:id
                       AND (NOT :errors OR outcome<>'VALID') ORDER BY row_number LIMIT :limit OFFSET :offset""",
                        id=import_id, errors=errors_only, limit=limit, offset=offset)


SNAPSHOT_SELECT = """SELECT s.*,r.id AS run_id FROM snapshots s LEFT JOIN runs r
                      ON r.snapshot_id=s.id AND r.rule_version=:rule WHERE s.merchant_id=:merchant"""


@api.get("/merchants/{merchant_id}/snapshots", response_model=list[s.Snapshot])
def snapshots_list(merchant_id: int, user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        return all_rows(conn, SNAPSHOT_SELECT + " ORDER BY s.id ASC LIMIT :limit OFFSET :offset",
                        merchant=merchant_id, rule=RULE_VERSION, limit=limit, offset=offset)


@api.post("/merchants/{merchant_id}/snapshots", status_code=201, response_model=s.Snapshot)
def snapshot_publish(merchant_id: int, body: s.SnapshotCreate, user: User):
    with engine.begin() as conn:
        merchant = auth.require_merchant(conn, merchant_id, user["id"])
        return publish(conn, merchant, user["id"], body.label.strip(), sorted(set(body.import_ids)),
                       body.accept_incomplete, body.review_note)


@api.get("/merchants/{merchant_id}/snapshots/{snapshot_id}", response_model=s.SnapshotDetail)
def snapshot_detail(merchant_id: int, snapshot_id: int, user: User):
    with engine.connect() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        item = one(conn, SNAPSHOT_SELECT + " AND s.id=:id", id=snapshot_id, merchant=merchant_id, rule=RULE_VERSION)
        if item is None:
            raise HTTPException(404, "Snapshot not found.")
        item["import_ids"] = q(conn, "SELECT import_id FROM snapshot_imports WHERE snapshot_id=:id ORDER BY import_id",
                               id=snapshot_id).scalars().all()
        return item


@api.post("/merchants/{merchant_id}/snapshots/{snapshot_id}/runs", status_code=202, response_model=s.Job)
def run_create(merchant_id: int, snapshot_id: int, user: User, key: Key = None):
    with engine.begin() as conn:
        auth.require_merchant(conn, merchant_id, user["id"])
        if not one(conn, "SELECT id FROM snapshots WHERE id=:id AND merchant_id=:merchant",
                   id=snapshot_id, merchant=merchant_id):
            raise HTTPException(404, "Snapshot not found.")
        return enqueue(conn, merchant_id, "RECONCILE", {"snapshot_id": snapshot_id}, key or f"snapshot:{snapshot_id}:{RULE_VERSION}")


@api.get("/jobs/{job_id}", response_model=s.Job)
def job_detail(job_id: int, user: User):
    with engine.connect() as conn:
        item = one(conn, """SELECT j.* FROM jobs j JOIN merchants m ON m.id=j.merchant_id
                   WHERE j.id=:id AND m.owner_id=:owner""", id=job_id, owner=user["id"])
        if not item:
            raise HTTPException(404, "Job not found.")
        return item


def require_run(conn, run_id, user):
    row = one(conn, """SELECT r.id,s.merchant_id FROM runs r JOIN snapshots s ON s.id=r.snapshot_id
              JOIN merchants m ON m.id=s.merchant_id WHERE r.id=:id AND m.owner_id=:owner""",
              id=run_id, owner=user)
    if not row:
        raise HTTPException(404, "Reconciliation run not found.")
    return row


@api.get("/runs/{run_id}/overview", response_model=s.Overview)
def overview(run_id: int, user: User):
    with engine.connect() as conn:
        require_run(conn, run_id, user["id"])
        return one(conn, """SELECT COUNT(*) AS payout_count,COUNT(*) FILTER(WHERE status='MATCHED') AS matched_count,
             (SELECT COUNT(*) FROM cases WHERE run_id=:run AND status='OPEN') AS case_count,
             COALESCE(SUM(difference_minor),0) AS difference_minor,
             COALESCE(SUM(expected_minor),0) AS expected_minor,COALESCE(SUM(bank_minor),0) AS bank_minor
             FROM payouts WHERE run_id=:run""", run=run_id)


@api.get("/runs/{run_id}/payouts", response_model=list[s.Payout])
def payout_list(run_id: int, user: User, status: s.PayoutStatus | None = None, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        require_run(conn, run_id, user["id"])
        return all_rows(conn, f"""SELECT {PAYOUT_FIELDS} FROM payouts p WHERE p.run_id=:run
                        AND (CAST(:status AS text) IS NULL OR p.status=:status)
                        ORDER BY p.payout_id LIMIT :limit OFFSET :offset""",
                        run=run_id, status=status, limit=limit, offset=offset)


@api.get("/runs/{run_id}/payouts/{payout_id:path}", response_model=s.PayoutDetail)
def payout_detail(run_id: int, payout_id: Annotated[str, Path(min_length=1, max_length=64)],
                  user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.begin() as conn:
        require_run(conn, run_id, user["id"])
        item = payout_evidence(conn, run_id, payout_id, limit, offset)
        if not item:
            raise HTTPException(404, "Payout not found in this snapshot.")
        item["evidence_bundle_id"] = create_evidence(conn, run_id, "get_payout_evidence",
                                                     {"payout_id": payout_id}, payout_result(item))
        return item


@api.get("/runs/{run_id}/cases", response_model=list[s.Case])
def cases_list(run_id: int, user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        require_run(conn, run_id, user["id"])
        return all_rows(conn, "SELECT * FROM cases WHERE run_id=:id ORDER BY id LIMIT :limit OFFSET :offset",
                        id=run_id, limit=limit, offset=offset)


def scoped_case(conn, case_id, user_id, lock=False):
    item = one(conn, """SELECT c.*,s.merchant_id FROM cases c JOIN runs r ON r.id=c.run_id
        JOIN snapshots s ON s.id=r.snapshot_id JOIN merchants m ON m.id=s.merchant_id
        WHERE c.id=:id AND m.owner_id=:owner""" + (" FOR UPDATE OF c" if lock else ""),
        id=case_id, owner=user_id)
    if not item:
        raise HTTPException(404, "Case not found.")
    return item


@api.get("/cases/{case_id}", response_model=s.CaseDetail)
def case_detail(case_id: int, user: User, limit: Limit = 100, offset: Offset = 0):
    with engine.connect() as conn:
        item = scoped_case(conn, case_id, user["id"])
        item["notes"] = all_rows(conn, """SELECT n.*,u.email AS author FROM case_notes n JOIN users u ON u.id=n.actor_id
                      WHERE n.case_id=:id ORDER BY n.id LIMIT :limit OFFSET :offset""",
                      id=case_id, limit=limit, offset=offset)
        return item


def add_case_note(case_id, user, body, kind):
    with engine.begin() as conn:
        item = scoped_case(conn, case_id, user["id"], lock=True)
        if kind == "RESOLUTION":
            if item["status"] == "RESOLVED":
                raise HTTPException(409, "This case already has a resolution.")
            q(conn, "UPDATE cases SET status='RESOLVED' WHERE id=:id", id=case_id)
        note = one(conn, """INSERT INTO case_notes(case_id,actor_id,kind,body)
            VALUES(:id,:user,:kind,:body) RETURNING *""", id=case_id, user=user["id"], kind=kind, body=body.body.strip())
        audit(conn, item["merchant_id"], user["id"], f"CASE_{kind}", {"case_id": case_id, "note_id": note["id"]})
        return {**note, "author": user["email"]}


@api.post("/cases/{case_id}/notes", status_code=201, response_model=s.Note)
def case_note(case_id: int, body: s.NoteCreate, user: User):
    return add_case_note(case_id, user, body, "NOTE")


@api.post("/cases/{case_id}/resolve", status_code=201, response_model=s.Note)
def case_resolve(case_id: int, body: s.NoteCreate, user: User):
    return add_case_note(case_id, user, body, "RESOLUTION")


def get_bundle(conn, evidence_id, user):
    item = one(conn, """SELECT e.*,r.snapshot_id,r.rule_version,s.merchant_id,s.source_label
        FROM evidence e JOIN runs r ON r.id=e.run_id JOIN snapshots s ON s.id=r.snapshot_id
        JOIN merchants m ON m.id=s.merchant_id WHERE e.id=:id AND m.owner_id=:owner""",
        id=evidence_id, owner=user)
    if not item:
        raise HTTPException(404, "Evidence bundle not found.")
    return item


@api.get("/evidence/{evidence_id}", response_model=s.Evidence)
def evidence_detail(evidence_id: int, user: User):
    with engine.connect() as conn:
        return get_bundle(conn, evidence_id, user["id"])


def csv_cell(value):
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or
                                   value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))):
        return "'" + value
    return value


def export_rows(bundle):
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    def emit(values):
        buffer.seek(0)
        buffer.truncate()
        writer.writerow([csv_cell(value) for value in values])
        return buffer.getvalue()

    for key, value in bundle.items():
        yield emit([key, json.dumps(value) if isinstance(value, dict) else value])
    payout_id = bundle["filters"].get("payout_id")
    if bundle["calculation"] in {"unmatched_count", "unmatched_total", "unmatched_list", "differences_total"}:
        yield emit([])
        yield emit(["payout_id", "currency", "expected_minor", "bank_minor", "difference_minor", "status", "event_at"])
        filters = bundle["filters"]
        date_range = filters.get("date_range") or {}
        with engine.connect() as conn:
            result = conn.execution_options(yield_per=200)
            for row in q(result, """SELECT payout_id,currency,expected_minor,bank_minor,difference_minor,status,event_at
                FROM payouts WHERE run_id=:run AND status=:status
                  AND (CAST(:start AS timestamptz) IS NULL OR event_at>=CAST(:start AS timestamptz))
                  AND (CAST(:end AS timestamptz) IS NULL OR event_at<CAST(:end AS timestamptz))
                ORDER BY payout_id""", run=bundle["run_id"], status=filters["status"],
                start=date_range.get("start"), end=date_range.get("end")):
                yield emit(row)
        return
    if not payout_id or bundle["calculation"] != "get_payout_evidence":
        return
    yield emit([])
    yield emit(["source", "record_id", "business_id", "minor_units", "currency", "file", "sha256", "logical_record"])
    with engine.connect() as conn:
        for source in ("events", "bank"):
            offset = 0
            while True:
                rows = source_records(conn, bundle["snapshot_id"], payout_id, source, 200, offset)
                for row in rows:
                    yield emit([source, row["id"], row["business_id"], row["amount_minor"], row["currency"],
                                row["filename"], row["sha256"], row["row_number"]])
                if len(rows) < 200:
                    break
                offset += len(rows)


@api.get("/evidence/{evidence_id}/export")
def evidence_export(evidence_id: int, user: User):
    with engine.connect() as conn:
        item = get_bundle(conn, evidence_id, user["id"])
    return StreamingResponse(export_rows(item), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="evidence-{evidence_id}.csv"'})


api.include_router(rag_router)
app.include_router(api)

