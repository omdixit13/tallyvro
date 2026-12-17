# Architecture

The React client sends same-origin requests through Vite during development or Nginx in Compose. FastAPI authenticates the session, validates the request, and checks the merchant owner before reading or changing data. SQLAlchemy Core executes parameterized PostgreSQL queries. Alembic applies ordered migrations.

```mermaid
flowchart LR
    B[React browser] --> N[Vite or Nginx] --> A[FastAPI]
    A --> P[(PostgreSQL)]
    A --> F[(Local file volume)]
    W[Worker] --> P
    W --> F
    W -. configured embeddings .-> O[OpenAI]
    A -. configured interpretation .-> O
```

**Import.** The API streams a spooled multipart upload to a generated path and computes SHA-256. A database uniqueness constraint identifies retry-equivalent files. The worker stages observations in batches and associates accepted rows with immutable canonical records. Parsing and database effects are committed in a worker transaction.

**Jobs.** Workers claim a queued or expired job with `FOR UPDATE SKIP LOCKED`, increment attempts, and set a lease and claim token. The execution transaction locks the job row before writing effects. A stale claim cannot write. Once that transaction begins, its row lock prevents concurrent recovery until the connection ends. PostgreSQL rolls back a crashed process, and the next worker reclaims its job after lease expiry. The progress counter advances when the processing transaction commits.

**Snapshots.** Publication uses a SQL window function to choose a single observation per canonical record, preferring its initial valid submission when selected. The snapshot stores both import membership and exact row provenance. It commits atomically with its audit event.

**Reconciliation.** One grouping pass calculates provider and bank aggregates separately with SQL FILTER clauses. The snapshot membership contains each canonical record once, which prevents bank credits from multiplying provider movements in a raw join. Runs and analyses use snapshot IDs, so the same records retain the same financial facts after later imports. An owner can close a case through a row-locked update which writes a resolution and audit event in the same transaction.

See the [SQLAlchemy PostgreSQL dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html), [PostgreSQL queue locking reference](https://www.postgresql.org/docs/current/sql-select.html), [FastAPI file uploads](https://fastapi.tiangolo.com/tutorial/request-files/), and [Alembic migration tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html).
