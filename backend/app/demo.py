from .auth import bootstrap_user
from .config import DEMO_DIR
from .db import all_rows, engine, one, q
from .documents import seed_demo_policy
from .imports import publish, stage_import, store_file, submit_import
from .reconcile import reconcile

INITIAL = "Initial settlement"
ADJUSTED = "After adjustment"


def build_demo(conn, merchant, user_id, stage, pending_files):
    q(conn, "SELECT pg_advisory_xact_lock(:id)", id=merchant["id"])
    label = INITIAL if stage == "initial" else ADJUSTED
    snapshot = one(conn, "SELECT id FROM snapshots WHERE merchant_id=:merchant AND label=:label",
                   merchant=merchant["id"], label=label)
    if snapshot:
        return {"snapshot_id": snapshot["id"], "run_id": reconcile(conn, snapshot["id"])}
    if stage == "initial":
        inputs = [("orders", "orders.csv"), ("events", "events.csv"), ("bank", "bank.csv")]
        ids = []
    else:
        initial = build_demo(conn, merchant, user_id, "initial", pending_files)
        ids = [row["import_id"] for row in all_rows(conn, """SELECT import_id FROM snapshot_imports
               WHERE snapshot_id=:snapshot""", snapshot=initial["snapshot_id"])]
        inputs = [("events", "adjustment.csv")]
    for source, name in inputs:
        with (DEMO_DIR / name).open("rb") as file:
            path, checksum = store_file(file)
        pending_files.append(path)
        item, fresh = submit_import(conn, merchant["id"], user_id, source, name, path, checksum)
        if not fresh:
            path.unlink(missing_ok=True)
        result = stage_import(conn, item["id"])
        if result.get("status") == "FAILED":
            raise RuntimeError("Bundled demo fixture failed CSV validation.")
        q(conn, """UPDATE jobs SET state='SUCCEEDED',started_at=COALESCE(started_at,now()),
            finished_at=now(),result=CAST(:result AS jsonb),total=:total,processed=:total,
            attempts=GREATEST(attempts,1),lease_until=NULL,claim_token=NULL,error_code=NULL,error_message=NULL
            WHERE id=:id""", id=item["job_id"], total=result["total_rows"],
          result='{"status":"STAGED","total_rows":%d}' % result["total_rows"])
        ids.append(item["id"])
    snapshot = publish(conn, merchant, user_id, label, ids)
    return {"snapshot_id": snapshot["id"], "run_id": reconcile(conn, snapshot["id"])}


def bootstrap_demo():
    user = bootstrap_user()
    if not user:
        return
    pending = []
    try:
        with engine.begin() as conn:
            q(conn, """INSERT INTO merchants(owner_id,ref,name,source_label)
                VALUES(:user,'DEMO','Settlement Demo','SYNTHETIC_DEMO') ON CONFLICT(owner_id,ref) DO NOTHING""",
              user=user["id"])
            merchant = one(conn, """SELECT * FROM merchants WHERE owner_id=:user
                AND ref='DEMO' AND source_label='SYNTHETIC_DEMO'""", user=user["id"])
            if merchant:
                build_demo(conn, merchant, user["id"], "initial", pending)
                seed_demo_policy(conn, merchant["id"], user["id"], pending)
    except BaseException:
        for path in pending:
            path.unlink(missing_ok=True)
        raise
