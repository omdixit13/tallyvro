# Test results

## Deterministic and mocked-provider tests

**20 passed** using Python 3.14.0 and a dedicated PostgreSQL 18.6 database on Windows. All three Alembic revisions were applied from a clean database before the integration runs. The final command was `python -m pytest -xq` with `TALLYVRO_INTEGRATION=1`, the disposable database URL and a separate upload directory.

Covered exact values and large JSON integer handling, timezone parsing, sign and currency rejection, multiline logical row numbering, concurrent identical uploads, reused keys with conflicting files, duplicate business records, explicit review, malformed-file quarantine, queue lease recovery, multiple bank candidates, no aggregate fanout, snapshot history, evidence export, role boundaries, and a race to resolve a case. Tests exercise two independent requests to one owner-scoped case. The local deployment has one owner per merchant. One warning concerns a deprecated anyio test-client alias.

The suite includes five mocked-provider tests. The deterministic 25-question evaluation verified 8/8 numeric fixtures, 5/5 labeled retrieval cases, 16/16 exact citation targets, and 11/11 expected abstentions. See [evidence and RAG](EVIDENCE_AND_RAG.md) for definitions and latency.

## UI

TypeScript type checking and the Vite production build passed. **Two Chrome Playwright journeys passed in 22.0 seconds.** One covered demo login, S104 calculations and source inspection, a deterministic answer, an exported CSV, the later adjustment, historical evidence and browser reload. At 390 px the browser confirmed no page-level horizontal overflow. The journey monitored uncaught page errors. The other created a test merchant, staged and inspected all three CSV sources, published a snapshot, ran reconciliation through the worker, verified a ₹1 difference, and recorded a note and resolution.

The design skill reported GATE: FAIL 12 on its second run. Its remaining checks include marketing page layout, CTA and motion requirements that the signed-in workbench and sign-in screen do not implement. Actual browser captures are in [screenshots](screenshots/).

An additional run of the demo journey verified that the fictional policy citation opens the authorized source passage and displays the expected text.

## Deployment and benchmark scope

The API, worker, and Chrome were run through local application entry points using an isolated portable PostgreSQL instance. After stopping and restarting the API, a new authenticated HTTP session read both persisted S104 results: 50,000 paise and zero paise. Docker was unavailable on the verification host. Live OpenAI calls and pgvector similarity execution were not verified. See [benchmarks](BENCHMARKS.md) for dataset sizes, measured stages, and read-only query plans.
