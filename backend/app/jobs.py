import json
import logging
import secrets

from fastapi import HTTPException
from sqlalchemy.exc import OperationalError

from .db import engine, one, q

LEASE_SECONDS = 90
MAX_ATTEMPTS = 3
logger = logging.getLogger(__name__)


def enqueue(conn, merchant_id, kind, payload, key=None):
    if key is not None and not 1 <= len(key) <= 120:
        raise HTTPException(422, "Idempotency-Key must contain 1 to 120 characters.")
    args = dict(merchant=merchant_id, kind=kind, key=key, payload=json.dumps(payload, sort_keys=True))
    job = one(conn, """INSERT INTO jobs(merchant_id,kind,idempotency_key,payload)
        VALUES(:merchant,:kind,:key,CAST(:payload AS jsonb))
        ON CONFLICT(merchant_id,kind,idempotency_key) DO NOTHING RETURNING *""", **args)
    if job is not None:
        return job
    job = one(conn, """SELECT * FROM jobs
        WHERE merchant_id=:merchant AND kind=:kind AND idempotency_key=:key""", **args)
    if job["payload"] != payload:
        raise HTTPException(409, "This idempotency key was used with a different payload.")
    return job


def claim():
    with engine.begin() as conn:
        q(conn, """WITH expired AS (
            SELECT id FROM jobs WHERE state='RUNNING' AND lease_until<=now()
              AND attempts>=:attempts FOR UPDATE SKIP LOCKED
        ), exhausted AS (
            UPDATE jobs j SET state='FAILED',finished_at=now(),error_code='LEASE_EXPIRED',
                error_message='Worker could not finish this job.',lease_until=NULL,claim_token=NULL
            FROM expired WHERE j.id=expired.id RETURNING j.kind,j.payload,j.error_message
        )
        UPDATE imports i SET status='FAILED',file_error=j.error_message
        FROM exhausted j WHERE j.kind='IMPORT' AND i.status='QUEUED'
          AND i.id=CAST(j.payload->>'import_id' AS bigint)""", attempts=MAX_ATTEMPTS)
        return one(conn, """WITH next AS (
            SELECT id FROM jobs WHERE (state='QUEUED' OR (state='RUNNING' AND lease_until<=now()))
              AND attempts<:attempts ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED
        ) UPDATE jobs j SET state='RUNNING',attempts=attempts+1,started_at=COALESCE(started_at,now()),
            lease_until=now()+:lease*interval '1 second',claim_token=:token,
            error_code=NULL,error_message=NULL
          FROM next WHERE j.id=next.id RETURNING j.*""",
                   attempts=MAX_ATTEMPTS, lease=LEASE_SECONDS, token=secrets.token_hex(16))


def handle(job):
    from .imports import stage_import
    from .reconcile import reconcile

    with engine.begin() as conn:
        # Holding this row lock fences stale workers and lets PostgreSQL release ownership on crash.
        owned = one(conn, """SELECT id FROM jobs WHERE id=:id AND claim_token=:token
              AND lease_until>now() AND state='RUNNING' FOR UPDATE""",
                    id=job["id"], token=job["claim_token"])
        if owned is None:
            return
        payload = job["payload"]
        if job["kind"] == "IMPORT":
            result = stage_import(conn, payload["import_id"])
        elif job["kind"] == "RECONCILE":
            result = {"run_id": reconcile(conn, payload["snapshot_id"])}
        else:
            from .rag import index_document
            result = index_document(conn, payload) or {}
        failed = result.get("status") == "FAILED"
        q(conn, """UPDATE jobs SET state=:state,finished_at=now(),lease_until=NULL,claim_token=NULL,
            result=CAST(:result AS jsonb),processed=:processed,total=:processed,
            error_code=:code,error_message=:message WHERE id=:id""",
          state="FAILED" if failed else "SUCCEEDED", id=job["id"], result=json.dumps(result),
          processed=result.get("total_rows", 1), code="INPUT_INVALID" if failed else None,
          message=result.get("error") if failed else None)


def process_one():
    job = claim()
    if job is None:
        return False
    try:
        handle(job)
    except Exception as exc:
        logger.warning("Job %s failed (%s)", job["id"], type(exc).__name__)
        retry = isinstance(exc, OperationalError) and job["attempts"] < MAX_ATTEMPTS
        with engine.begin() as conn:
            failed_job = one(conn, """UPDATE jobs SET state=:state,
                finished_at=CASE WHEN :retry THEN NULL ELSE now() END,
                lease_until=NULL,claim_token=NULL,error_code='PROCESSING_ERROR',
                error_message='Processing failed. Check the input and worker health.'
                WHERE id=:id AND claim_token=:token RETURNING id""",
                state="QUEUED" if retry else "FAILED", retry=retry, id=job["id"], token=job["claim_token"])
            if failed_job and not retry and job["kind"] == "IMPORT":
                q(conn, "UPDATE imports SET status='FAILED',file_error='Processing failed.' WHERE id=:id",
                  id=job["payload"]["import_id"])
    return True
