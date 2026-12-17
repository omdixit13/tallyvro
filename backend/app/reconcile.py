import json

from .config import TIMEZONE
from .db import all_rows, one, q

RULE_VERSION = "1.0.0"
PAYOUT_FIELDS = """p.payout_id,p.currency,p.expected_minor,p.bank_minor,p.difference_minor,
                   p.status,p.rationale,p.event_at"""


def reconcile(conn, snapshot_id):
    snapshot = one(conn, "SELECT * FROM snapshots WHERE id=:id FOR UPDATE", id=snapshot_id)
    previous = one(conn, "SELECT id FROM runs WHERE snapshot_id=:id AND rule_version=:rule",
                   id=snapshot_id, rule=RULE_VERSION)
    if previous:
        return previous["id"]
    run_id = q(conn, "INSERT INTO runs(snapshot_id,rule_version) VALUES(:id,:rule) RETURNING id",
               id=snapshot_id, rule=RULE_VERSION).scalar_one()
    params = dict(snapshot=snapshot_id, run=run_id, incomplete=snapshot["incomplete"])
    q(conn, """
        WITH movements AS (
            SELECT payout_ref,currency,
                SUM(amount_minor) FILTER (WHERE source='events') AS expected,
                MAX(occurred_at) FILTER (WHERE source='events') AS event_at,
                COUNT(*) FILTER (WHERE source='bank') AS entries,
                MIN(r.id) FILTER (WHERE source='bank') AS bank_id,
                SUM(amount_minor) FILTER (WHERE source='bank') AS amount
            FROM snapshot_records sr JOIN records r ON r.id=sr.record_id
            WHERE sr.snapshot_id=:snapshot AND r.source IN ('events','bank') AND payout_ref IS NOT NULL
            GROUP BY payout_ref,currency
            HAVING COUNT(*) FILTER (WHERE source='events')>0
        )
        INSERT INTO payouts(run_id,payout_id,currency,expected_minor,bank_minor,difference_minor,
                            status,rationale,event_at,bank_record_id)
        SELECT :run,payout_ref,currency,expected,
            CASE WHEN entries=1 THEN amount END,
            CASE WHEN entries=1 THEN expected-amount END,
            CASE WHEN entries>1 THEN 'AMBIGUOUS'
                 WHEN :incomplete THEN 'INCOMPLETE_DATA'
                 WHEN entries=0 THEN 'UNMATCHED'
                 WHEN expected=amount THEN 'MATCHED'
                 ELSE 'DIFFERENCE' END,
            CASE WHEN entries>1 THEN 'Several bank credits share this payout reference. Review the mapping.'
                 WHEN :incomplete THEN 'The snapshot was published with incomplete data.'
                 WHEN entries=0 THEN 'No bank credit with this payout reference appears in this snapshot.'
                 WHEN expected=amount THEN 'One bank credit shares the payout reference and amount.'
                 ELSE 'The explicit bank credit differs from the provider total. The difference is unexplained.' END,
            event_at, CASE WHEN entries=1 THEN bank_id END
        FROM movements
    """, **params)
    q(conn, """INSERT INTO cases(run_id,kind,subject_ref,summary)
        SELECT :run,'PAYOUT',payout_id,rationale FROM payouts WHERE run_id=:run AND status<>'MATCHED'""", **params)
    q(conn, """
        WITH membership AS (
            SELECT r.* FROM snapshot_records sr JOIN records r ON r.id=sr.record_id
            WHERE sr.snapshot_id=:snapshot
        ), orders AS (
            SELECT business_id,amount_minor,payload->>'status' AS status FROM membership WHERE source='orders'
        ), captures AS (
            SELECT payload->>'order_id' AS order_id, COUNT(*) AS captures,SUM(amount_minor) AS amount
            FROM membership WHERE source='events' AND payload->>'event_type'='CAPTURE'
              AND payload->>'order_id' IS NOT NULL GROUP BY payload->>'order_id'
        ), repeated_payments AS (
            SELECT payload->>'payment_id' AS payment_id FROM membership
            WHERE source='events' AND payload->>'event_type'='CAPTURE'
            GROUP BY payload->>'payment_id' HAVING COUNT(*)>1
        )
        INSERT INTO cases(run_id,kind,subject_ref,summary)
        SELECT :run,'ORDER',o.business_id,
          CASE WHEN c.captures IS NULL THEN 'No captured payment for this eligible order.'
               WHEN c.captures>1 THEN 'Split or partial payment mapping requires review.'
               ELSE 'The capture differs from the order amount. Partial payments require review.' END
          FROM orders o LEFT JOIN captures c ON c.order_id=o.business_id
          WHERE (o.status IN ('PAID','REFUNDED') AND c.captures IS NULL) OR c.captures>1 OR c.amount<>o.amount_minor
        UNION ALL
        SELECT :run,'CAPTURE',e.business_id,'Capture without a known order.'
          FROM membership e WHERE e.source='events' AND e.payload->>'event_type'='CAPTURE'
            AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.business_id=e.payload->>'order_id')
        UNION ALL
        SELECT :run,'PAYMENT',payment_id,'Repeated captured payment ID requires review.' FROM repeated_payments
        UNION ALL
        SELECT :run,'BANK',b.business_id,'No provider payout for this bank credit reference.'
          FROM membership b WHERE b.source='bank' AND NOT EXISTS (
            SELECT 1 FROM payouts p WHERE p.run_id=:run AND p.payout_id=b.payout_ref AND p.currency=b.currency)
        UNION ALL
        SELECT :run,'UNASSIGNED_EVENT',e.business_id,'Provider movement has no payout assignment.'
          FROM membership e WHERE e.source='events' AND e.payout_ref IS NULL
        UNION ALL
        SELECT DISTINCT :run,'IMPORT_'||st.outcome,r.source||'/'||r.business_id,st.error
          FROM snapshot_imports si JOIN staged_rows st ON st.import_id=si.import_id
          JOIN records r ON r.id=st.record_id WHERE si.snapshot_id=:snapshot
          AND st.outcome IN ('DUPLICATE','CONFLICT')
    """, **params)
    return run_id


def payout_evidence(conn, run_id, payout_id, limit=100, offset=0):
    detail = one(conn, f"""SELECT {PAYOUT_FIELDS},p.run_id,s.id AS snapshot_id,s.source_label,
            s.incomplete,s.merchant_id,r.rule_version,c.id AS case_id
        FROM payouts p JOIN runs r ON r.id=p.run_id JOIN snapshots s ON s.id=r.snapshot_id
        LEFT JOIN cases c ON c.run_id=p.run_id AND c.kind='PAYOUT' AND c.subject_ref=p.payout_id
        WHERE p.run_id=:run AND p.payout_id=:payout""", run=run_id, payout=payout_id)
    if not detail:
        return None
    detail["events"] = source_records(conn, detail["snapshot_id"], payout_id, "events", limit, offset)
    detail["bank"] = source_records(conn, detail["snapshot_id"], payout_id, "bank", limit, offset)
    detail["groups"] = all_rows(conn, """SELECT r.payload->>'event_type' AS event_type,
            CAST(SUM(r.amount_minor) AS bigint) AS amount_minor,COUNT(*) AS record_count
        FROM snapshots s JOIN snapshot_records sr ON sr.snapshot_id=s.id
        JOIN records r ON r.id=sr.record_id AND r.merchant_id=s.merchant_id
        WHERE s.id=:snapshot AND r.source='events' AND r.payout_ref=:payout
        GROUP BY 1 ORDER BY CASE r.payload->>'event_type' WHEN 'CAPTURE' THEN 1
          WHEN 'REFUND' THEN 2 WHEN 'FEE' THEN 3 ELSE 4 END""", snapshot=detail["snapshot_id"], payout=payout_id)
    return detail


def source_records(conn, snapshot_id, payout_id, source, limit, offset):
    return all_rows(conn, """SELECT r.id,r.business_id,r.amount_minor,r.currency,r.occurred_at,
        r.payload->>'event_type' AS event_type, i.id AS import_id,i.filename,i.sha256,i.created_at AS uploaded_at,
        st.row_number,st.line_start,st.line_end,st.raw
        FROM snapshots s JOIN snapshot_records sr ON sr.snapshot_id=s.id
        JOIN records r ON r.id=sr.record_id AND r.merchant_id=s.merchant_id
        JOIN imports i ON i.id=sr.import_id
        JOIN staged_rows st ON st.import_id=sr.import_id AND st.row_number=sr.row_number
        WHERE s.id=:snapshot AND r.source=:source AND r.payout_ref=:payout
        ORDER BY r.occurred_at,r.id LIMIT :limit OFFSET :offset""",
        snapshot=snapshot_id, source=source, payout=payout_id, limit=limit, offset=offset)


def create_evidence(conn, run_id, calculation, filters, result):
    filters = {"timezone": TIMEZONE, "currency": "INR", "unit": "minor", "version": "1",
               "date_range": None, **filters}
    return q(conn, """INSERT INTO evidence(run_id,calculation,filters,result)
        VALUES(:run,:type,CAST(:filters AS jsonb),CAST(:result AS jsonb)) RETURNING id""",
        run=run_id, type=calculation, filters=json.dumps(filters), result=json.dumps(result)).scalar_one()


def payout_result(detail):
    return {key: detail[key] for key in ("expected_minor", "bank_minor", "difference_minor", "status", "groups")}
