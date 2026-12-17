import csv
import io
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import imports
from app.auth import COOKIE, digest
from app.config import DEMO_DIR, DEMO_EMAIL
from app.db import engine, q
from app.jobs import claim, process_one
from app.main import app, csv_cell
from app.schemas import Overview

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture(scope="module")
def client():
    if os.getenv("TALLYVRO_INTEGRATION") != "1":
        pytest.skip("Set TALLYVRO_INTEGRATION=1 with a migrated isolated PostgreSQL database.")
    with TestClient(app) as session:
        response = session.post("/api/v1/auth/login", json={
            "email": DEMO_EMAIL, "password": os.environ["TALLYVRO_DEMO_PASSWORD"],
        })
        assert response.status_code == 200, response.text
        yield session


def call(client, method, route, status=200, **kwargs):
    response = client.request(method, "/api/v1" + route, **kwargs)
    assert response.status_code == status, response.text
    return response.json()


@pytest.mark.parametrize("input_value,output", [
    ("=1+1", "'=1+1"), ("\ttext", "'\ttext"), (" -123", "' -123"), (-123, -123), ("0001", "0001"),
])
def test_csv_escape(input_value, output):
    assert csv_cell(input_value) == output


def test_money_survives_json_without_javascript_rounding():
    exact = 9_007_199_254_740_993
    summary = Overview(payout_count=1, matched_count=1, case_count=0, difference_minor=1,
                       expected_minor=exact, bank_minor=exact - 1)
    assert summary.model_dump(mode="json")["expected_minor"] == str(exact)
    assert summary.model_dump(mode="json")["difference_minor"] == 1


def test_normalize_money_and_time():
    with (DEMO_DIR / "events.csv").open() as file:
        sample = next(csv.DictReader(file))
    canonical = imports.normalize(sample, "events", "DEMO")
    assert canonical["amount_minor"] == 6_000_000
    assert canonical["occurred_at"].isoformat() == "2026-11-03T03:32:00+00:00"
    assert canonical["payload"]["order_id"] == "0001"
    for changes in ({"amount_minor": "120.50"}, {"amount_minor": "-1"}, {"amount_minor": "0"},
                    {"currency": "USD"}, {"occurred_at": "2026-11-03T09:02:00"}):
        with pytest.raises(ValueError):
            imports.normalize({**sample, **changes}, "events", "DEMO")


def test_multiline_counts():
    stream = io.StringIO('merchant_ref,bank_entry_id,booked_at,amount_minor,currency,payout_reference,bank_reference\n'
                         'D,B,2026-11-05T00:00:00Z,101,INR,P,"a\nb"\n')
    row, = list(imports.observations(csv.reader(stream), "bank", "D"))
    assert (row["row_number"], row["line_start"], row["line_end"]) == (2, 2, 3)


def test_history_audit_reviewer_race_and_scope(client):
    demo = next(m for m in call(client, "GET", "/merchants") if m["source_label"] == "SYNTHETIC_DEMO")
    path = f'/merchants/{demo["id"]}/demo'
    initial = call(client, "POST", path, json={"stage": "initial"})
    adjusted = call(client, "POST", path, json={"stage": "adjustment"})
    original_path = f'/runs/{initial["run_id"]}/payouts/S104'
    original = call(client, "GET", original_path)
    later = call(client, "GET", f'/runs/{adjusted["run_id"]}/payouts/S104')
    assert (original["expected_minor"], original["bank_minor"], original["difference_minor"]) == (9_300_000, 9_250_000, 50_000)
    assert sum(r["amount_minor"] for r in original["events"]) == 9_300_000
    assert len(original["events"]) == 4
    assert "unexplained" in original["rationale"].lower()
    assert (later["expected_minor"], later["bank_minor"], later["difference_minor"]) == (9_250_000, 9_250_000, 0)
    assert [(r["business_id"], r["amount_minor"]) for r in later["events"] if r["event_type"] == "ADJUSTMENT"] == [("A001", -50_000)]
    assert call(client, "GET", original_path)["difference_minor"] == 50_000
    evidence = f'/evidence/{original["evidence_bundle_id"]}'
    assert call(client, "GET", evidence)["source_label"] == "SYNTHETIC_DEMO"
    export = client.get("/api/v1" + evidence + "/export")
    assert export.status_code == 200 and "B104" in export.text and "C001" in export.text
    assert client.get("/api/v1" + evidence, cookies={COOKIE: "invalid"}).status_code == 401
    conversations = f'/merchants/{demo["id"]}/conversations'
    conversation = call(client, "POST", conversations, 201, json={"snapshot_id": initial["snapshot_id"]})
    message = call(client, "POST", f'{conversations}/{conversation["id"]}/messages', 201,
                   json={"question": "How many unmatched payouts are in this snapshot?"})
    answer = message["response"]
    assert answer["verified_facts"]["count"] == 1
    aggregate = client.get(f'/api/v1/evidence/{answer["evidence_bundle_id"]}/export')
    assert aggregate.status_code == 200
    assert ["S106", "INR", "125000", "", "", "UNMATCHED"] in [
        row[:6] for row in csv.reader(io.StringIO(aggregate.text))
    ]
    token = uuid4().hex
    with engine.begin() as conn:
        outsider = q(conn, "INSERT INTO users(email,password_hash) VALUES(:email,'unused') RETURNING id",
                     email=f"{token}@example.invalid").scalar_one()
        q(conn, """INSERT INTO sessions(token_hash,user_id,expires_at)
          VALUES(:hash,:id,now()+interval '1 hour')""", hash=digest(token), id=outsider)
        case_id = q(conn, """INSERT INTO cases(run_id,kind,subject_ref,summary)
            VALUES(:run,'TEST_REVIEW',:subject,'Concurrency test') RETURNING id""",
            run=initial["run_id"], subject=token).scalar_one()
    with TestClient(app) as second:
        second.cookies.set(COOKIE, token)
        for route in (original_path, evidence, evidence + "/export", f"/cases/{case_id}", path.removesuffix("/demo")):
            assert second.get("/api/v1" + route).status_code == 404
    resolve = f"/api/v1/cases/{case_id}/resolve"
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(resolve, json={"body": "Reviewed source evidence."}).status_code,
                                range(2)))
    assert sorted(results) == [201, 409]
    details = call(client, "GET", f"/cases/{case_id}")
    assert details["status"] == "RESOLVED" and len(details["notes"]) == 1
    with engine.connect() as conn:
        assert q(conn, "SELECT count(*) FROM audit WHERE action='CASE_RESOLUTION' AND details->>'case_id'=:id",
                 id=str(case_id)).scalar_one() == 1


def test_import_idempotency_review_and_lease(client):
    ref = "T" + uuid4().hex[:10]
    merchant = call(client, "POST", "/merchants", 201, json={"ref": ref, "name": ref, "source_label": "TEST_MODE"})
    base = f'/merchants/{merchant["id"]}'

    def upload(source, name, content, key=None):
        headers = {"Idempotency-Key": key} if key else {}
        return client.post("/api/v1" + base + "/imports", files={"file": (name, content, "text/csv")},
                           data={"source": source, "schema_version": "1"}, headers=headers)

    def fixture(name):
        return (DEMO_DIR / name).read_text().replace("DEMO,", ref + ",").encode()

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda name: upload("orders", name, fixture("orders.csv"), "same"), ("a.csv", "b.csv")))
    assert {r.status_code for r in replies} == {202}
    assert replies[0].json()["id"] == replies[1].json()["id"]
    assert upload("orders", "c.csv", fixture("orders.csv").replace(b"6000000", b"6000001"), "same").status_code == 409
    orders = replies[0].json()
    while True:
        abandoned = claim()
        assert abandoned is not None
        if abandoned["id"] == orders["job_id"]:
            break
        from app.jobs import handle
        handle(abandoned)
    with engine.begin() as conn:
        q(conn, "UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=:id", id=abandoned["id"])
    assert process_one()
    assert call(client, "GET", f'/jobs/{orders["job_id"]}')["attempts"] == 2
    events = upload("events", "events.csv", fixture("events.csv")).json()
    bank = upload("bank", "bank.csv", fixture("bank.csv")).json()
    conflict = upload("orders", "conflicts.csv", fixture("orders.csv").replace(b"6000000", b"6000001")).json()
    assert upload("bank", "illegal.txt", b"x").status_code == 422
    while process_one():
        pass
    rows = call(client, "GET", f'{base}/imports/{conflict["id"]}/rows')
    assert [r["outcome"] for r in rows].count("CONFLICT") == 1
    assert [r["outcome"] for r in rows].count("DUPLICATE") == 4
    selected = [orders["id"], events["id"], bank["id"], conflict["id"]]
    body = {"label": "review", "import_ids": selected}
    call(client, "POST", base + "/snapshots", 409, json=body)
    snapshot = call(client, "POST", base + "/snapshots", 201, json={
        **body, "accept_incomplete": True, "review_note": "Accept the quarantined conflicting order.",
    })
    assert snapshot["incomplete"]
    run_path = f'{base}/snapshots/{snapshot["id"]}/runs'
    first = call(client, "POST", run_path, 202)
    second = call(client, "POST", run_path, 202)
    assert first["id"] == second["id"]
    assert process_one()
    completed = call(client, "GET", f'/jobs/{first["id"]}')
    payout = call(client, "GET", f'/runs/{completed["result"]["run_id"]}/payouts/S104')
    assert payout["status"] == "INCOMPLETE_DATA"
    assert payout["expected_minor"] == 9_300_000


def test_ambiguous_bank_credit_and_parser_quarantine(client):
    ref = "B" + uuid4().hex[:10]
    merchant = call(client, "POST", "/merchants", 201, json={"ref": ref, "name": ref, "source_label": "TEST_MODE"})
    base = f'/merchants/{merchant["id"]}'

    def upload(source, content):
        return call(client, "POST", base + "/imports", 202, files={"file": (source + ".csv", content)},
                    data={"source": source})

    orders, events, bank = [
        (DEMO_DIR / f"{source}.csv").read_text().replace("DEMO,", ref + ",")
        for source in ("orders", "events", "bank")
    ]
    malformed = upload("bank", bank + f'{ref},B999,2026-11-06T10:00:00Z,1,INR,,"broken')
    while process_one():
        pass
    failed = call(client, "GET", f'/jobs/{malformed["job_id"]}')
    assert failed["state"] == "FAILED"
    assert len(call(client, "GET", f'{base}/imports/{malformed["id"]}/rows')) == 2
    ids = [upload("orders", orders)["id"], upload("events", events)["id"],
           upload("bank", bank + f"{ref},B204,2026-11-06T10:00:00Z,1000,INR,S104,CASE-2\n")["id"]]
    while process_one():
        pass
    snapshot = call(client, "POST", base + "/snapshots", 201, json={"label": "ambiguous", "import_ids": ids})
    queued = call(client, "POST", f'{base}/snapshots/{snapshot["id"]}/runs', 202)
    assert process_one()
    job = call(client, "GET", f'/jobs/{queued["id"]}')
    route = f'/runs/{job["result"]["run_id"]}/payouts'
    ambiguous = call(client, "GET", route + "/S104")
    assert ambiguous["status"] == "AMBIGUOUS"
    assert ambiguous["bank_minor"] is None and ambiguous["difference_minor"] is None
    assert {row["business_id"] for row in ambiguous["bank"]} == {"B104", "B204"}
    assert call(client, "GET", route + "/S105")["status"] == "MATCHED"

