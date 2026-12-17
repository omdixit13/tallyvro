import csv
import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from .config import DATA_DIR
from .db import all_rows, one, q
from .jobs import enqueue

HEADERS = {
    "orders": "merchant_ref order_id ordered_at amount_minor currency status".split(),
    "events": "merchant_ref event_id event_type payment_id order_id related_event_id payout_id occurred_at amount_minor currency".split(),
    "bank": "merchant_ref bank_entry_id booked_at amount_minor currency payout_reference bank_reference".split(),
}
ID_FIELD = {"orders": "order_id", "events": "event_id", "bank": "bank_entry_id"}
DATE_FIELD = {"orders": "ordered_at", "events": "occurred_at", "bank": "booked_at"}
OPTIONAL = {"orders": set(), "events": {"payment_id", "order_id", "related_event_id", "payout_id"},
            "bank": {"payout_reference"}}
SIGNS = {"CAPTURE": 1, "FEE": -1, "REFUND": -1, "ADJUSTMENT": 0}
ORDER_STATUSES = {"PAID", "PENDING", "CANCELLED", "REFUNDED"}
MAX_BYTES = 256 * 1024 * 1024
MAX_AMOUNT = 10**12
BATCH_SIZE = 1000
csv.field_size_limit(16_384)


def dump(value):
    return json.dumps(value, ensure_ascii=True)


def normalize(raw, source, merchant):
    if any("\x00" in value for value in raw.values()):
        raise ValueError("Null bytes are unsupported.")
    for name, value in raw.items():
        if len(value) > (128 if name == "bank_reference" else 64):
            raise ValueError(f"{name} exceeds the field limit.")
        if not value and name not in OPTIONAL[source]:
            raise ValueError(f"{name} is required.")
    if raw["merchant_ref"] != merchant:
        raise ValueError("merchant_ref must match the selected merchant.")
    if raw["currency"] != "INR":
        raise ValueError("Only INR is supported.")
    amount_text = raw["amount_minor"]
    if not re.fullmatch(r"-?[0-9]{1,13}", amount_text):
        raise ValueError("amount_minor must be an integer in paise.")
    amount = int(Decimal(amount_text))
    if abs(amount) > MAX_AMOUNT:
        raise ValueError("Amount exceeds the supported range.")
    date_text = raw[DATE_FIELD[source]]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})", date_text):
        raise ValueError("Timestamp must be ISO 8601 with a timezone offset.")
    try:
        occurred = datetime.fromisoformat(date_text).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Timestamp is outside the supported calendar.") from exc
    payout = None
    extra = {}
    if source == "orders":
        if raw["status"] not in ORDER_STATUSES or amount <= 0:
            raise ValueError("Order requires a supported status and a positive amount.")
        extra["status"] = raw["status"]
    elif source == "events":
        event = raw["event_type"]
        if event not in SIGNS or not amount or (SIGNS[event] and SIGNS[event] * amount < 0):
            raise ValueError("Event type and signed amount contradict the contract.")
        if event == "CAPTURE" and not raw["payment_id"]:
            raise ValueError("CAPTURE requires payment_id.")
        extra = {k: raw[k] or None for k in ("event_type", "payment_id", "order_id", "related_event_id")}
        payout = raw["payout_id"] or None
    else:
        if amount <= 0:
            raise ValueError("Bank credit requires a positive amount.")
        payout = raw["payout_reference"] or None
        extra["bank_reference"] = raw["bank_reference"]
    return dict(business_id=raw[ID_FIELD[source]], occurred_at=occurred, amount_minor=amount,
                currency="INR", payout_ref=payout, payload=extra)


def store_file(file):
    directory = DATA_DIR / "imports"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / uuid4().hex
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("xb") as target:
            while block := file.read(1024 * 1024):
                size += len(block)
                if size > MAX_BYTES:
                    raise HTTPException(413, "CSV files are limited to 256 MiB.")
                digest.update(block)
                target.write(block)
        if not size:
            raise HTTPException(422, "CSV file is empty.")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path, digest.hexdigest()


def submit_import(conn, merchant_id, user_id, source, filename, path, checksum, key=None):
    if source not in HEADERS:
        raise HTTPException(422, "Unknown CSV source.")
    filename = Path(filename.replace("\\", "/")).name[:255] or f"{source}.csv"
    item = one(conn, """INSERT INTO imports(merchant_id,uploader_id,source,filename,storage_name,sha256,schema_version)
       VALUES(:merchant,:user,:source,:filename,:storage,:hash,1)
       ON CONFLICT(merchant_id,source,sha256) DO NOTHING RETURNING *""",
       merchant=merchant_id, user=user_id, source=source, filename=filename, storage=path.name, hash=checksum)
    fresh = item is not None
    if not fresh:
        item = one(conn, """SELECT * FROM imports WHERE merchant_id=:merchant AND source=:source AND sha256=:hash""",
                   merchant=merchant_id, source=source, hash=checksum)
    payload = {"import_id": item["id"]}
    if fresh:
        job = enqueue(conn, merchant_id, "IMPORT", payload)
    else:
        job = one(conn, """SELECT id FROM jobs WHERE merchant_id=:merchant AND kind='IMPORT'
                    AND payload->>'import_id'=:import_id ORDER BY id LIMIT 1""",
                  merchant=merchant_id, import_id=str(item["id"]))
    if key:
        q(conn, """INSERT INTO import_keys(merchant_id,key,import_id) VALUES(:merchant,:key,:id)
                   ON CONFLICT(merchant_id,key) DO NOTHING""", merchant=merchant_id, key=key, id=item["id"])
        claimed = q(conn, "SELECT import_id FROM import_keys WHERE merchant_id=:merchant AND key=:key",
                    merchant=merchant_id, key=key).scalar_one()
        if claimed != item["id"]:
            raise HTTPException(409, "This idempotency key was used with a different file.")
    item["job_id"] = job["id"]
    return item, fresh


def observations(reader, source, merchant):
    header = next(reader, [])
    if len(header) != len(set(header)) or set(header) != set(HEADERS[source]):
        raise ValueError("CSV header does not match schema version 1 for this source.")
    last_line = reader.line_num
    for number, values in enumerate(reader, 2):
        start = last_line + 1
        last_line = reader.line_num
        raw = dict(zip(header, values))
        row = dict(row_number=number, line_start=start, line_end=last_line, raw=raw,
                   outcome="VALID", error=None, record_id=None)
        try:
            if len(values) != len(header):
                row["raw"] = {"fields": values}
                raise ValueError("Wrong number of fields.")
            row["normalized"] = normalize(raw, source, merchant)
        except ValueError as exc:
            row["outcome"] = "INVALID"
            row["error"] = str(exc)
        yield row


def save_batch(conn, item, rows, counts):
    candidates = {}
    for row in rows:
        if row["outcome"] == "VALID":
            candidate = row["normalized"]
            candidates.setdefault(candidate["business_id"], {**candidate, "row_number": row["row_number"]})
    if candidates:
        params = [dict(candidate, merchant=item["merchant_id"], source=item["source"], import_id=item["id"],
                       payload=dump(candidate["payload"])) for candidate in candidates.values()]
        conn.execute(text("""INSERT INTO records(merchant_id,source,business_id,occurred_at,amount_minor,
            currency,payout_ref,payload,import_id,row_number)
            VALUES(:merchant,:source,:business_id,:occurred_at,:amount_minor,:currency,:payout_ref,
              CAST(:payload AS jsonb),:import_id,:row_number)
            ON CONFLICT(merchant_id,source,business_id) DO NOTHING"""), params)
        known = {rec["business_id"]: rec for rec in all_rows(conn, """SELECT * FROM records
            WHERE merchant_id=:merchant AND source=:source AND business_id=ANY(:ids)""",
            merchant=item["merchant_id"], source=item["source"], ids=list(candidates))}
    for row in rows:
        normalized = row.pop("normalized", None)
        if normalized:
            record = known[normalized["business_id"]]
            row["record_id"] = record["id"]
            if record["import_id"] != item["id"] or record["row_number"] != row["row_number"]:
                same = all(record[field] == value for field, value in normalized.items())
                row["outcome"] = "DUPLICATE" if same else "CONFLICT"
                row["error"] = ("Already known business ID." if same else
                                "Business ID conflicts with the preserved canonical record.")
        counts[row["outcome"]] += 1
        row["raw"] = dump(row["raw"]).replace("\\u0000", "\\\\u0000")
        row["import_id"] = item["id"]
    conn.execute(text("""INSERT INTO staged_rows(import_id,row_number,line_start,line_end,raw,outcome,error,record_id)
       VALUES(:import_id,:row_number,:line_start,:line_end,CAST(:raw AS jsonb),:outcome,:error,:record_id)"""), rows)


def stage_import(conn, import_id):
    item = one(conn, """SELECT i.*,m.ref FROM imports i JOIN merchants m ON m.id=i.merchant_id
                        WHERE i.id=:id FOR UPDATE OF i""", id=import_id)
    if item["status"] == "STAGED":
        return {"total_rows": item["total_rows"]}
    # Serialize canonical inserts within a merchant so independent batches acquire locks in a consistent order.
    q(conn, "SELECT pg_advisory_xact_lock(:id)", id=item["merchant_id"])
    counts = dict.fromkeys(("VALID", "INVALID", "DUPLICATE", "CONFLICT"), 0)
    batch = []
    try:
        with (DATA_DIR / "imports" / item["storage_name"]).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file, strict=True)
            for row in observations(reader, item["source"], item["ref"]):
                batch.append(row)
                if len(batch) == BATCH_SIZE:
                    save_batch(conn, item, batch, counts)
                    batch.clear()
            if batch:
                save_batch(conn, item, batch, counts)
    except (UnicodeError, csv.Error, ValueError) as exc:
        for row in batch:
            if row["outcome"] == "VALID":
                row["outcome"] = "INVALID"
                row["error"] = "Record quarantined because the file could not be completely parsed."
                row.pop("normalized", None)
        if batch:
            save_batch(conn, item, batch, counts)
        error = str(exc) if type(exc) is ValueError else "Malformed CSV or unsupported encoding."
        q(conn, """UPDATE imports SET status='FAILED',file_error=:error,total_rows=:total,
                invalid_rows=:invalid,duplicate_rows=:duplicates,conflict_rows=:conflicts WHERE id=:id""",
          error=error, total=sum(counts.values()), invalid=counts["INVALID"],
          duplicates=counts["DUPLICATE"], conflicts=counts["CONFLICT"], id=import_id)
        # Valid observations in a failed file must not become the canonical owner of a later ID.
        q(conn, """UPDATE staged_rows SET record_id=NULL WHERE import_id=:id""", id=import_id)
        q(conn, "DELETE FROM records WHERE import_id=:id", id=import_id)
        return {"status": "FAILED", "error": error, "total_rows": sum(counts.values())}
    q(conn, """UPDATE imports SET status='STAGED',total_rows=:total,invalid_rows=:invalid,
        duplicate_rows=:duplicates,conflict_rows=:conflicts WHERE id=:id""",
      total=sum(counts.values()), invalid=counts["INVALID"], duplicates=counts["DUPLICATE"],
      conflicts=counts["CONFLICT"], id=import_id)
    return {"status": "STAGED", "total_rows": sum(counts.values())}


def publish(conn, merchant, user, label, import_ids, accept_incomplete=False, review_note=None):
    items = all_rows(conn, """SELECT * FROM imports WHERE merchant_id=:merchant AND id=ANY(:ids)""",
                     merchant=merchant["id"], ids=import_ids)
    if len(items) != len(import_ids) or any(row["status"] != "STAGED" for row in items):
        raise HTTPException(409, "Select staged imports from this merchant.")
    missing_source = set(HEADERS) != {row["source"] for row in items}
    incomplete = missing_source or any(row["invalid_rows"] or row["conflict_rows"] for row in items)
    if incomplete and not (accept_incomplete and review_note and review_note.strip()):
        raise HTTPException(409, "Incomplete snapshots require explicit acceptance and a review note.")
    result = one(conn, """INSERT INTO snapshots(merchant_id,label,source_label,incomplete,review_note)
       VALUES(:merchant,:label,:source,:incomplete,:note)
       ON CONFLICT(merchant_id,label) DO NOTHING RETURNING *""",
       merchant=merchant["id"], label=label, source=merchant["source_label"], incomplete=incomplete, note=review_note)
    if result is None:
        raise HTTPException(409, "A snapshot with this label already exists.")
    q(conn, """INSERT INTO snapshot_imports(snapshot_id,import_id)
          SELECT :snapshot,id FROM imports WHERE id=ANY(:ids)""", snapshot=result["id"], ids=import_ids)
    q(conn, """INSERT INTO snapshot_records(snapshot_id,record_id,import_id,row_number)
        SELECT :snapshot,record_id,import_id,row_number FROM (
            SELECT record_id,import_id,row_number,
              row_number() OVER(PARTITION BY record_id ORDER BY
                CASE outcome WHEN 'VALID' THEN 0 ELSE 1 END,import_id,row_number) AS position
            FROM staged_rows WHERE import_id=ANY(:ids) AND outcome IN ('VALID','DUPLICATE')
        ) ranked WHERE position=1""", snapshot=result["id"], ids=import_ids)
    audit(conn, merchant["id"], user, "SNAPSHOT_PUBLISHED",
          {"snapshot_id": result["id"], "import_ids": import_ids, "incomplete": incomplete, "review_note": review_note})
    return result


def audit(conn, merchant, actor, action, details):
    q(conn, """INSERT INTO audit(merchant_id,actor_id,action,details)
               VALUES(:merchant,:actor,:action,CAST(:details AS jsonb))""",
      merchant=merchant, actor=actor, action=action, details=dump(details))
