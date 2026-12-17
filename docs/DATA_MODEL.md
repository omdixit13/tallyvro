# Data model

```mermaid
erDiagram
    USERS ||--o{ MERCHANTS : owns
    USERS ||--o{ SESSIONS : authenticates
    MERCHANTS ||--o{ IMPORTS : receives
    MERCHANTS ||--o{ JOBS : queues
    IMPORTS ||--o{ STAGED_ROWS : preserves
    RECORDS o|--o{ STAGED_ROWS : referenced_by
    IMPORTS ||--o{ RECORDS : first_observed_in
    MERCHANTS ||--o{ SNAPSHOTS : publishes
    SNAPSHOTS ||--o{ SNAPSHOT_IMPORTS : selects
    IMPORTS ||--o{ SNAPSHOT_IMPORTS : selected_in
    SNAPSHOTS ||--o{ SNAPSHOT_RECORDS : includes
    RECORDS ||--o{ SNAPSHOT_RECORDS : included_in
    SNAPSHOTS ||--o{ RUNS : reconciled_by
    RUNS ||--o{ PAYOUTS : calculates
    RUNS ||--o{ CASES : raises
    CASES ||--o{ CASE_NOTES : records
    RUNS ||--o{ EVIDENCE : anchors
    MERCHANTS ||--o{ DOCUMENT_VERSIONS : scopes
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : indexes
    DOCUMENT_CHUNKS ||--o{ DOCUMENT_EMBEDDINGS : embeds
    MERCHANTS ||--o{ CONVERSATIONS : scopes
    CONVERSATIONS ||--o{ INVESTIGATION_MESSAGES : stores
```

`records` uses a shared envelope for the three CSV sources. Occurrence timestamp, amount, currency, and payout reference are relational columns. Type-specific attributes are validated JSON. The unique key is merchant, source, and business ID.

The associations `snapshot_imports` and `snapshot_records` represent many-to-many membership. The second also points to a concrete staged row. This lets a snapshot use an identical observation from a later file even if the original canonical observation is outside that snapshot.

Payouts use a unique run, payout and currency key. A unique run and bank-record pair prevents reuse after matching. A run is unique per snapshot and rule version. Case notes and audit entries preserve review decisions. A partial unique index permits one resolution per case.

Indexes support queue claims, import-job lookup, rejected-row pagination, payout filtering, source lookup, and case history. PostgreSQL full-text indexing uses a GIN index over document chunk search vectors. The reproducible schema is in `backend/alembic/versions`.
