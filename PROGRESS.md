# TALLYVRO implementation checklist

- [x] Inspect the workspace and product brief.
- [x] Implement canonical CSV ingestion and immutable snapshot membership.
- [x] Implement PostgreSQL reconciliation and persisted evidence.
- [x] Connect API, worker, and React investigation interface.
- [x] Verify lexical document retrieval and deterministic conversation behavior.
- [x] Run PostgreSQL tests, browser journeys, and a measured 10,000-event benchmark.
- [x] Complete setup, architecture, security, and first-release learning documentation.
- [ ] Verify the Compose runtime, pgvector execution, and the live OpenAI integration.
- [ ] Verify a complete million-event benchmark.

## Decisions

- Isolate TALLYVRO in this directory alongside the existing workspace projects.
- Use PostgreSQL Core queries with bound parameters and Alembic migrations.
- Model uploaded observations separately from canonical records. Snapshot membership selects the accepted imports, and reads deduplicate canonical IDs.
- Keep the product UI focused on the case ledger, reconciliation amounts, and source evidence. Use the design skill's sharp geometry, grid alignment, quiet interaction states, and keyboard navigation.
- Use a local mounted file store and separate durable worker. A local PostgreSQL runtime can verify the stack when Docker is unavailable.
- Replace the payout aggregate join with one filtered grouping after observing a slow plan on fresh snapshot memberships.

See [test results](docs/TEST_RESULTS.md), [benchmarks](docs/BENCHMARKS.md), and [limitations](docs/LIMITATIONS.md) for the verified scope.
