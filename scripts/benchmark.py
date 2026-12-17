"""Benchmark a disposable TALLYVRO workspace using generated TEST_MODE data."""

import argparse
import http.client
import importlib.metadata
import json
import math
import os
import platform
import secrets
import shutil
import statistics
import sys
import tempfile
import time
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit


class Api:
    def __init__(self, base: str) -> None:
        self.base = urlsplit(base)
        if self.base.scheme not in {"http", "https"} or not self.base.hostname:
            raise ValueError("API base must use http or https")
        self.cookies: dict[str, str] = {}

    def request(self, method: str, path: str, payload=None, upload=None):
        headers = {"Accept": "application/json"}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        connection_type = (
            http.client.HTTPSConnection if self.base.scheme == "https" else http.client.HTTPConnection
        )
        connection = connection_type(self.base.hostname, self.base.port, timeout=120)
        route = self.base.path.rstrip("/") + "/api/v1" + path
        try:
            if upload:
                self._upload(connection, method, route, headers, *upload)
            else:
                body = None
                if payload is not None:
                    body = json.dumps(payload).encode("utf-8")
                    headers["Content-Type"] = "application/json"
                connection.request(method, route, body, headers)
            response = connection.getresponse()
            for header, value in response.getheaders():
                if header.lower() == "set-cookie":
                    self.cookies.update({key: item.value for key, item in SimpleCookie(value).items()})
            body = response.read()
            if response.status >= 400:
                raise RuntimeError(f"{method} {path} returned HTTP {response.status}: {body[:500]!r}")
            return json.loads(body)
        finally:
            connection.close()

    @staticmethod
    def _upload(connection, method, route, headers, fields, path, filename, content_type) -> None:
        boundary = secrets.token_hex(16)
        prefix = ("".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
            for key, value in fields.items()
        ) + (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f'Content-Type: {content_type}\r\n\r\n'
        )).encode("ascii")
        suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
        connection.putrequest(method, route)
        for name, value in headers.items():
            connection.putheader(name, value)
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(len(prefix) + path.stat().st_size + len(suffix)))
        connection.endheaders(prefix)
        with path.open("rb") as data:
            shutil.copyfileobj(data, ConnectionWriter(connection), length=1024 * 1024)
        connection.send(suffix)

    def wait(self, job_id: int, timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.request("GET", f"/jobs/{job_id}")
            if job["state"] == "SUCCEEDED":
                return job
            if job["state"] == "FAILED":
                raise RuntimeError(f"Job {job_id} failed: {job['error_code']} {job['error_message']}")
            time.sleep(0.25)
        raise TimeoutError(f"Timed out waiting for job {job_id}")


class ConnectionWriter:
    def __init__(self, connection) -> None:
        self.connection = connection

    def write(self, data: bytes) -> None:
        self.connection.send(data)


def latency(sample_count: int, call) -> dict:
    call()
    samples = []
    for _ in range(sample_count):
        started = time.perf_counter()
        call()
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    return {
        "samples": sample_count,
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(samples[math.ceil(sample_count * 0.95) - 1], 3),
        "max_ms": round(samples[-1], 3),
    }


def check_payout(actual: dict, expected: dict) -> None:
    actual_fields = {field: actual[field] for field in expected}
    if actual_fields != expected or actual["source_label"] != "TEST_MODE":
        raise AssertionError(f"Payout verification failed: expected {expected}, got {actual_fields}")


def document_benchmark(api, merchant_path, directory, job_timeout, samples) -> dict:
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        policy = Path(temp) / "benchmark-policy.md"
        policy.write_text(
            "# Fictional benchmark policy\n\nTEST_MODE synthetic material. "
            "A processing fee appears as a signed ledger event.\n",
            encoding="utf-8",
        )
        doc = api.request(
            "POST", f"{merchant_path}/documents",
            upload=({"effective_from": "2026-01-01"}, policy, policy.name, "text/markdown"),
        )
        api.wait(doc["job"]["id"], job_timeout)
    search_path = f"{merchant_path}/documents/search?q=processing%20fee"
    retrieval = api.request("GET", search_path)["items"]
    matching = [item for item in retrieval if item["document_version_id"] == doc["document"]["id"]]
    if len(matching) != 1 or matching[0]["retrieval"] != "lexical":
        raise AssertionError("The known synthetic policy did not return one expected lexical passage")
    passage_path = matching[0]["url"].removeprefix("/api/v1")
    if "processing fee" not in api.request("GET", passage_path)["text"]:
        raise AssertionError("The cited passage did not match the uploaded document")
    return latency(samples, lambda: api.request("GET", search_path))


def postgres_stats(dsn: str, run_id: int) -> dict:
    import psycopg

    query = """
        SELECT payout_id, expected_minor FROM payouts
        WHERE run_id = %s AND status = %s ORDER BY payout_id LIMIT 25
    """
    params = (run_id, "INCOMPLETE_DATA")
    stats = {}
    previous_rows = None
    with psycopg.connect(dsn) as connection:
        for label, indexes in (("index_scan_disabled", False), ("default_planner", True)):
            with connection.transaction(), connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                if not indexes:
                    cursor.execute("SET LOCAL enable_indexscan = off")
                    cursor.execute("SET LOCAL enable_indexonlyscan = off")
                    cursor.execute("SET LOCAL enable_bitmapscan = off")
                cursor.execute(query, params)
                rows = cursor.fetchall()
                if not rows:
                    raise AssertionError("The benchmark read must return representative rows")
                if previous_rows is not None and rows != previous_rows:
                    raise AssertionError("The two access paths returned different rows")
                previous_rows = rows
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query, params)
                stats[label] = cursor.fetchone()[0][0]
        with connection.cursor() as cursor:
            cursor.execute("SELECT version(), pg_database_size(current_database())")
            stats["postgres_version"], stats["database_bytes"] = cursor.fetchone()
    stats["conditions"] = (
        "Run-scoped read, same verified result, warm-up before each plan, "
        "index scan types disabled in one transaction only"
    )
    return stats


def run(args) -> dict:
    dataset = json.loads((args.data / "expected.json").read_text(encoding="utf-8"))
    if dataset["dataset_source"] != "TEST_MODE":
        raise ValueError("Benchmark accepts only the generator's TEST_MODE workload")
    api = Api(args.api)
    api.request("POST", "/auth/login", {"email": args.email, "password": args.password})
    merchant = api.request(
        "POST", "/merchants",
        {"name": f"Benchmark seed {dataset['seed']}", "ref": dataset["merchant_ref"], "source_label": "TEST_MODE"},
    )
    merchant_path = f"/merchants/{merchant['id']}"
    imports = {}
    timings = {}

    def upload(source: str, filename: str, alternate_name: str | None = None) -> dict:
        started = time.perf_counter()
        result = api.request(
            "POST", f"{merchant_path}/imports",
            upload=({"source": source, "schema_version": 1}, args.data / filename,
                    alternate_name or filename, "text/csv"),
        )
        api.wait(result["job_id"], args.job_timeout)
        if not alternate_name:
            elapsed = time.perf_counter() - started
            rows = dataset["incremental_csv_rows"] if filename == "events-next.csv" else dataset["base_csv_rows"][source]
            timings[filename] = {"rows": rows, "seconds": round(elapsed, 4), "rows_per_second": round(rows / elapsed, 1)}
        return result

    for source in ("orders", "events", "bank"):
        imports[source] = upload(source, f"{source}.csv")["id"]
    renamed = upload("events", "events.csv", "events-renamed.csv")
    if renamed["id"] != imports["events"]:
        raise AssertionError("A filename-only retry created a different import")

    def reconcile(label: str, import_ids: list[int]) -> int:
        snapshot = api.request(
            "POST", f"{merchant_path}/snapshots",
            {"label": label, "import_ids": import_ids, "accept_incomplete": True,
             "review_note": "Benchmark knowingly includes quarantined TEST_MODE records."},
        )
        started = time.perf_counter()
        job = api.request("POST", f"{merchant_path}/snapshots/{snapshot['id']}/runs")
        completed = api.wait(job["id"], args.job_timeout)
        timings[label] = {"reconcile_seconds": round(time.perf_counter() - started, 4)}
        return completed["result"]["run_id"]

    base_import_ids = list(imports.values())
    first = reconcile("Base", base_import_ids)
    first_payout = f"/runs/{first}/payouts/S104"
    expected = dataset["known_base_payouts"]["S104"]
    check_payout(api.request("GET", first_payout), expected)

    adjustment_id = upload("events", "events-next.csv")["id"]
    second = reconcile("With adjustment", [*base_import_ids, adjustment_id])
    check_payout(api.request("GET", f"/runs/{second}/payouts/S104"), dataset["known_next_s104"])
    check_payout(api.request("GET", first_payout), expected)

    result = {
        "dataset_source": "TEST_MODE",
        "seed": dataset["seed"],
        "base_csv_rows": dataset["base_csv_rows"],
        "host": {
            "platform": platform.platform(), "python": platform.python_version(),
            "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
        },
        "verified": {
            "renamed_retry": True, "s104_base_minor": 50_000, "s104_adjusted_minor": 0,
            "history": True,
        },
        "job_timings": timings,
        "http_latency": {
            "conditions": "One warm-up, sequential requests, new HTTP connection per request, same API and database",
            "overview": latency(args.samples, lambda: api.request("GET", f"/runs/{first}/overview")),
            "payout_evidence": latency(args.samples, lambda: api.request("GET", first_payout)),
        },
    }
    if not args.skip_documents:
        result["http_latency"]["document_lexical_search"] = document_benchmark(
            api, merchant_path, args.data, args.job_timeout, args.samples,
        )
        result["verified"]["lexical_citation"] = True
    if args.postgres_dsn:
        result["postgres"] = postgres_stats(args.postgres_dsn, first)
    result["client_dependencies"] = {}
    for package in ("fastapi", "sqlalchemy", "psycopg", "uvicorn"):
        try:
            result["client_dependencies"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            continue
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--email", default="demo@tallyvro.local")
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--job-timeout", type=float, default=600)
    parser.add_argument("--skip-documents", action="store_true", help="Measure financial workflow only")
    args = parser.parse_args()
    args.password = os.environ.get("TALLYVRO_BENCH_PASSWORD", "tallyvro-demo-local")
    args.postgres_dsn = os.environ.get("TALLYVRO_BENCH_POSTGRES_DSN")
    if args.samples < 20:
        parser.error("Use at least 20 requests for a p95 sample")
    try:
        report = json.dumps(run(args), indent=2) + "\n"
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Benchmark stopped: {error}\n")
    if args.output:
        with args.output.open("x", encoding="utf-8") as file:
            file.write(report)
    sys.stdout.write(report)


if __name__ == "__main__":
    main()
