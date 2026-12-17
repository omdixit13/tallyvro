# TALLYVRO

![Tracing the ₹500 gap in S104](docs/screenshots/explorer.png)

TALLYVRO reconciles orders, payment provider balance events, and bank credits. A reviewer can inspect an unexplained difference, open the underlying CSV rows, record a decision, and export a reproducible evidence bundle. The bundled merchant uses synthetic INR data.

## [Open the interactive sample](https://tallyvro.vercel.app)

Choose S104 and select Fees. The payment records total ₹93,000 after refunds and fees. The bank shows ₹92,500. Switch to After adjustment to see how A001 changes the expected amount while the deposit stays fixed. S106 has no linked deposit, so its bank amount remains unknown.

The public Vercel build reads only three bundled synthetic CSV files. It calculates in integer paise in the browser. The Three.js layers represent steps, with equal thickness regardless of amount. Keyboard users can select the corresponding rows. The same rows work without WebGL.

Run `npm ci`, `npm run showcase` and `npx vite preview --outDir dist/showcase` from frontend with Node 22. Run `npx playwright test --config showcase.config.ts` with Playwright Chromium installed.

## Start the full application locally

Use Docker for sign-in, imports, the PostgreSQL queue, investigations and evidence exports. Keep this demo on localhost. The demo account is shared and unsuitable for real financial data.

From this directory, with Docker Compose installed:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Open [TALLYVRO](http://localhost:5173). Sign in with **demo@tallyvro.local** and **tallyvro-demo-local** unless you changed the password before first start. Interactive API docs are at [localhost:8000/docs](http://localhost:8000/docs). PostgreSQL and uploaded originals persist in named volumes. Run `docker compose down` to stop the stack and preserve data.

The API migrates the database and seeds the initial demo on first start. For a native setup, run PostgreSQL, point `DATABASE_URL` at it, and start the API and worker in separate terminals using the same environment:

```powershell
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock
$env:DATABASE_URL = 'postgresql+psycopg://tallyvro:<password>@127.0.0.1:5432/tallyvro'
$env:TALLYVRO_DEMO_PASSWORD = 'tallyvro-demo-local'
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

From another terminal in `backend`, set the same database and data directory variables, then run `.venv/Scripts/python -m app.worker`. In `frontend`, run `npm ci` and `npm run dev`.

## Five-minute demo

1. Select **Initial settlement** and open **S104** in Payouts. Captures of ₹100,000, refunds of ₹5,000, and fees of ₹2,000 yield ₹93,000 expected. The explicit bank credit is ₹92,500. The ₹500 difference is unexplained.
2. Inspect a movement in the source drawer. Compare its logical record number, file checksum, and raw values. Export the evidence CSV.
3. Ask **Why does S104 show a difference?** Ask **Was the fee actually recorded for S104?** The movement table shows the fee already included in the total.
4. Apply the synthetic adjustment and open **After adjustment**. Event **A001** subtracts ₹500 and the difference becomes ₹0. Switch back to the first snapshot to see the original ₹500.
5. Open an investigation case, add a note, and record a resolution. A reviewer decision is stored independently of the published financial calculation.

To import your own data, create a USER-PROVIDED merchant, upload the three CSV types, review staging outcomes, publish a snapshot, and queue reconciliation. Source labels SYNTHETIC DEMO, USER-PROVIDED, and TEST MODE distinguish the provenance of the dataset. Uploaded data represents what the source files contain.

![S104 investigation in the initial synthetic snapshot](docs/screenshots/payout-s104.png)

[Login screen](docs/screenshots/login.png) · [Mobile investigation](docs/screenshots/payout-s104-mobile.png)

## AI configuration

The default mode runs deterministic numerical answers and PostgreSQL lexical search. To enable optional OpenAI interpretation and embedding retrieval, set `OPENAI_API_KEY` in `.env` before starting the stack with pgvector. Model defaults are `gpt-4o-mini` and `text-embedding-3-small`. External use of excerpts from user documents is off by default. See [Evidence and RAG](docs/EVIDENCE_AND_RAG.md) for the provider data contract.

## Verification commands

```powershell
cd backend
.venv/Scripts/python -m pytest -q
# For database tests, use a disposable migrated DB and the demo password above.
$env:TALLYVRO_INTEGRATION = '1'
.venv/Scripts/python -m pytest -q
```

```powershell
cd frontend
npm ci
npm run typecheck
npm run build
npx playwright install chromium
npm run test:e2e
```

```powershell
python scripts/generate_data.py --records 10000 --output .local/benchmark-10k
python scripts/benchmark.py --data .local/benchmark-10k --output .local/benchmark-10k.json
```

See [test results](docs/TEST_RESULTS.md), [benchmark details](docs/BENCHMARKS.md), and [known limitations](docs/LIMITATIONS.md) for the verification scope.

## Project notes

- [Architecture](docs/ARCHITECTURE.md), [data model](docs/DATA_MODEL.md), [API](docs/API.md), [CSV schemas](docs/CSV_FORMATS.md), [reconciliation rules](docs/RECONCILIATION_RULES.md)
- [Security review](docs/SECURITY_REVIEW.md), [build checklist](PROGRESS.md), [changelog](docs/CHANGELOG.md)
- [Theory book](docs/TALLYVRO_THEORY_BOOK.md) · [A4 PDF](docs/TALLYVRO_THEORY_BOOK.pdf)
- [Build guide](docs/TALLYVRO_BUILD_GUIDE.md) · [A4 PDF](docs/TALLYVRO_BUILD_GUIDE.pdf)
- [Learning progress and exercises](docs/LEARNING_PROGRESS.md), [interview preparation](docs/INTERVIEW_PREPARATION.md)
