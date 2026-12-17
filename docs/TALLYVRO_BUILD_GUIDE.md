# TALLYVRO Build Guide

First-release learning edition | Reproduce the application from its entry points

Start each command in the `tallyvro` directory unless a step names a different directory. The diagrams are illustrative. The balances in the S104 walkthrough are from the included synthetic fixture.

## 01. Start the services

**Goal and theory.** Compose starts PostgreSQL, the API, the worker, and the frontend. A migration gives a fresh database the same constraints as an existing development database.

```sh
docker compose up --build
```

**Files and logic.** Inspect `compose.yaml`, `backend/alembic.ini`, `backend/alembic/env.py` and `backend/alembic/versions/core.sql`. Read `backend/app/config.py` to see how the connection and storage volume are configured.

**Expected result and verification.** Open `http://localhost:5173` and the API schema at `http://localhost:8000/docs`. Check service logs if the API is still starting.

**Common errors and modification.** If a local port is in use, change the published port and update the browser/API settings together. Create a new Alembic revision when changing schema on a previously initialized database.

```diagram
Request flow | The browser calls the API; database state survives requests and worker restarts.
React browser > FastAPI routes > PostgreSQL
PostgreSQL jobs > Worker > PostgreSQL result
```

```diagram
Relational model | The join table allows one record to contribute to several immutable snapshots.
Merchant 1:N Import > Import 1:N Staged row > Staged row N:1 Record
Snapshot 1:N Membership > Membership N:1 Record
Snapshot 1:N Run > Run 1:N Case > Case 1:N Note
Run 1:N Payout > Run 1:N Evidence bundle
```

## 02. Log in and inspect access

**Goal and theory.** The local demo uses a stored password hash and a server-managed cookie. Merchant ownership is checked again on scoped reads and writes.

**Files and logic.** In `backend/app/auth.py`, follow `login`, `current_user` and `require_merchant`. Compare cookie security settings with `backend/app/config.py`. The migrations create users, sessions and merchant ownership relationships.

**Expected result and verification.** In the local demo use `demo@tallyvro.local` with `tallyvro-demo-local`. In the browser network panel inspect the successful login and the following current-user request. Log out and reload. An unauthenticated request should require a fresh login.

**Common errors and modification.** A production Secure cookie needs HTTPS. Local HTTP uses the documented demo setting. For a production identity system, add enrollment and operator controls before extending the role model.

```diagram
Authentication flow | A scoped operation checks the session and then the resource owner.
Browser credentials > Password verifier > Session cookie
Cookie on request > Session lookup > Merchant ownership check
```

```screenshot
screenshots/login.png
Actual browser capture. Local TALLYVRO sign-in screen.
```

## 03. Stage three CSV files

**Goal and theory.** Uploads preserve byte identity and logical-row provenance. Staging validates source records before publication.

**Files and logic.** `backend/demo/orders.csv`, `backend/demo/events.csv`, and `backend/demo/bank.csv` are the initial inputs. Read `normalize`, `store_file`, `observations`, `save_batch`, and `stage_import` in `backend/app/imports.py`. Follow the import's content hash and a row's normalized ID through the SQL schema.

**Expected result and verification.** Open Imports, use a merchant whose reference matches the file rows, and upload the correct source type for each file. Watch the durable job status reach SUCCEEDED. Review counts and any quarantined rows. Repeat an upload with the same bytes and a different filename, then compare the import identifier.

**Common errors and modification.** A header for the wrong source or unsupported schema version fails validation. An invalid amount, timestamp, or conflicting ID remains visible in the error list. A new provider should have an explicit mapper into the documented canonical fields.

```diagram
Import lifecycle | The published snapshot includes reviewed membership and records any incomplete-data decision.
Upload bytes > SHA-256 + import > Queued job
Stream CSV > Valid or quarantined > Review and publish
```

## 04. Observe the worker and publish a snapshot

**Goal and theory.** Durable jobs survive request completion. Snapshot publication commits membership in a transaction.

**Files and logic.** Read `backend/app/jobs.py`, `backend/app/worker.py` and `publish` in `backend/app/imports.py`. Track the job ID through enqueue, claim and handling. Track the snapshot ID through membership creation.

```sh
docker compose logs worker
```

**Expected result and verification.** Publish a snapshot from the staged orders, events and bank files. If rows are invalid or conflicting, review them and record a reason before accepting incomplete data. On a disposable environment, stop the worker while an import is queued, then start it and watch the same job finish.

**Common errors and modification.** A permanently broken input needs correction. Waiting for a failed job does not repair it. Adjust batch sizes only after measuring memory, throughput, and rollback behavior.

```diagram
Background job states | Expiry and bounded retries return recoverable work to the claim path.
QUEUED > RUNNING with lease > SUCCEEDED
Expired or recoverable claim > Bounded retry > RUNNING or FAILED
```

## 05. Reconcile S104 and inspect evidence

**Goal and theory.** Signed provider events determine the expected amount. A unique explicit bank reference identifies the comparison.

**Files and logic.** Read `reconcile` and `payout_evidence` in `backend/app/reconcile.py`. Follow the payout-and-currency grouping. SQL FILTER expressions keep the provider sum and bank candidate count separate inside that group. The UI displays bank and event rows from the same snapshot.

```text
Capture total    INR 100,000
Refund total     INR  -5,000
Fee total        INR  -2,000
Expected         INR  93,000
Bank             INR  92,500
Difference       INR     500 unexplained
```

**Expected result and verification.** Open S104 in the bootstrapped Initial settlement demo run. Inspect the events, bank row and formula. Use the demo adjustment action, or import `backend/demo/adjustment.csv` as events and publish it with the initial imports. Run the second snapshot and inspect S104 again. The later difference is zero. Reopen the original run and confirm INR 500 is still displayed.

**Common errors and modification.** Avoid multiplying provider movements by joining raw rows to multiple bank credits. A change to expected payout semantics needs a new rule version and a fixture with independently calculated expected totals.

```diagram
Reconciliation flow | Group by payout and currency and calculate separate values for each source.
Signed events > Sum by payout + currency > Expected amount
Bank credits > Count explicit candidates > Match or review
Expected + eligible bank > Compare integer amounts > Case when needed
```

```diagram
Evidence provenance | The source record number returns the reviewer to the submitted file.
Displayed amount > Evidence bundle > Run + rule version
Run snapshot > Record membership > Import file + logical row
```

## 06. Review a case and export evidence

**Goal and theory.** An investigation decision is a separate audit fact. Exported evidence should remain attributable to the selected run.

**Files and logic.** Inspect `backend/alembic/versions/core.sql` for cases, notes and the unique resolution constraint. Follow the case endpoints in the running OpenAPI reference and compare the persisted record with the UI timeline.

**Expected result and verification.** Open the S104 case, write a note, and resolve the investigation with a reason. Reload the case and verify the timeline. Export the report and compare the amounts and run identifiers with the displayed evidence. Resolving a case records a reviewer decision. The original financial difference remains reproducible.

**Common errors and modification.** If another reviewer has already resolved the case, refresh and inspect the timeline. A future reopening workflow should add explicit audit semantics and a concurrency test.

```screenshot
screenshots/payout-s104.png
Actual browser capture. Synthetic S104 investigation with the first snapshot's INR 500 difference.
```

## 07. Upload a policy and ask a supported question

**Goal and theory.** The application retrieves authorized source passages. Numerical facts come from named server-side operations. Optional model assistance uses bounded inputs.

**Files and logic.** Open `backend/app/documents.py`, `backend/app/rag.py` and `backend/app/openai_provider.py`. Trace document upload, extraction, chunks, scoped retrieval and answer validation. Consult `docs/EVIDENCE_AND_RAG.md` for supported questions and provider configuration.

**Expected result and verification.** Use the indexed Fictional demo payout policy or upload a text or Markdown policy clearly labeled fictional. Wait for indexing. Ask whether the policy permits the fee. Open its source passage. Ask whether S104 has a fee event, then compare the answer with the payout evidence. With model credentials absent, verify that the mode states AI generation is unavailable.

**Common errors and modification.** A scanned PDF may have no extractable text. Use a text-based file or perform OCR separately. When adding an intent, define its typed inputs, SQL semantics and evaluation cases before using it from conversation.

```diagram
Retrieval and generation | Numerical claims come from bounded SQL operations with evidence IDs.
Document > Extract + chunk > Merchant-scoped index
Question + context > Typed tool + retrieval > Verified facts + passages
Bounded inputs > Optional model validation > Response + citations
```

## 08. Verify and measure

**Goal and theory.** Run application checks, then measure the same workload under documented conditions. A generated workload alone establishes generator behavior.

```sh
python scripts/generate_data.py --records 10000 --output .local/bench-10k
python scripts/benchmark.py --data .local/bench-10k --output .local/bench-10k.json
```

**Files and logic.** `scripts/generate_data.py` streams deterministic rows and writes `expected.json` separately. `scripts/benchmark.py` checks renamed retries, historical S104 amounts and a lexical citation through HTTP. It samples the same endpoints repeatedly. An optional PostgreSQL DSN enables read-only query-plan measurement and result comparison.

**Expected result and verification.** Use a disposable stack and a fresh merchant reference per run. Compare the report's dataset size, seed, exact checks, job duration and HTTP sample count with your test conditions. See `docs/TEST_RESULTS.md` and `docs/BENCHMARKS.md` for the checks and measurements from this release.

**Common errors and modification.** Upload limits can stop a generated workload before processing. Large runs require explicit resource budgets and may need file partitioning. Keep the underlying data and correctness assertions identical when comparing query plans.
