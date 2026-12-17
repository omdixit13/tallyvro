# Benchmarks

The benchmark uses synthetic `TEST_MODE` data only. Its record count refers to **base provider-event CSV rows**, including deliberately invalid, duplicate and conflicting rows. Orders and bank credits are additional rows. A one-row adjustment is uploaded separately for a second snapshot.

Run in a disposable, migrated stack with an API and worker. These commands generate three sizes without importing more than the size selected in the final command.

```sh
python scripts/generate_data.py --records 10000 --seed 104 --merchant-ref bench-10k --output .local/bench-10k
python scripts/generate_data.py --records 100000 --seed 104 --merchant-ref bench-100k --output .local/bench-100k
python scripts/generate_data.py --records 1000000 --seed 104 --merchant-ref bench-1m --output .local/bench-1m
python scripts/benchmark.py --data .local/bench-10k --output .local/bench-10k.json
```

Use a new merchant reference on each run. The harness uploads files sequentially over HTTP, stages them through the worker, verifies a renamed retry, reconciles both snapshots, and checks exact S104 amounts against the independent manifest. It also uploads a fictional policy and opens a returned lexical citation. Use `--skip-documents` to measure the reconciliation workflow alone.

Set `TALLYVRO_BENCH_POSTGRES_DSN` to the local benchmark database's raw psycopg DSN and run the harness with the backend environment's Python to record database size and plans. The default Compose database has no host port, so use a disposable local database or expose a dedicated loopback port within the disposable environment. Set `TALLYVRO_BENCH_PASSWORD` when the benchmark login differs from the local default.

## Measurement method

- Import time includes transfer, enqueue, worker staging and polling. Throughput counts submitted CSV rows, including quarantined rows.
- Reconciliation time includes enqueue, worker processing and polling. Snapshot publication occurs before the measured reconciliation job.
- HTTP latency defaults to 30 sequential samples after one warm-up per endpoint, with a fresh connection per request and a shared running API and database. The reported p95 is the 29th sorted sample at this size.
- The optional SQL comparison uses the same verified query and output with index scans disabled in a read-only transaction and with the default planner in a second transaction. Each plan has one untimed result check before `EXPLAIN (ANALYZE, BUFFERS)`. This estimates the effect of the index access path on one read workload.
- Live model calls and spend are outside this deterministic benchmark.

## 10,000-event run

The separate Windows 11 loopback stack used PostgreSQL 18.6, Python 3.14.0, FastAPI 0.121.3, SQLAlchemy 2.0.44, psycopg 3.2.13, Uvicorn 0.38.0 and an Intel CPU with 12 logical processors. Seed 104 produced 10,000 base events, 9,993 orders and 9,993 bank rows. The one-row adjustment came later. The database, including the startup demo, both benchmark snapshots, normalized and staged evidence, jobs and document tables, occupied 46,880,447 bytes at measurement.

The harness verified the identical import after a filename change, the 50,000-paise base difference, the zero-paise adjusted difference, historical reproducibility and the authorized lexical citation.

| Stage | Rows | Wall seconds | Rows/second |
|---|---:|---:|---:|
| Orders upload and stage | 9,993 | 1.640 | 6,092 |
| Events upload and stage | 10,000 | 2.927 | 3,417 |
| Bank upload and stage | 9,993 | 3.012 | 3,318 |
| Initial reconciliation | | 62.006 | |
| Adjusted reconciliation | | 57.390 | |

| HTTP read | Samples | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|---:|
| Overview | 30 | 32.220 | 47.857 | 48.640 |
| Payout evidence | 30 | 29.542 | 38.326 | 42.961 |
| Lexical document search | 30 | 25.839 | 34.435 | 34.770 |

Windows `PeakWorkingSet64` sampled while the second reconciliation was active reported process-lifetime peaks of 164,589,568 bytes for the API and 142,585,856 bytes for the worker up to that point. These are point-in-time observations from a running stack. The PostgreSQL processes were excluded from this application-memory figure.

### Indexed access path

The representative read returns the first 25 payout IDs and expected amounts for one run with status `INCOMPLETE_DATA`, ordered by payout ID. The two runs of the SQL returned identical rows.

| Plan configuration | Observed plan | Execution ms | Shared hits | Shared reads |
|---|---|---:|---:|---:|
| Index and bitmap scans disabled locally | Sequential scan plus top-N sort | 3.162 | 426 | 0 |
| Default planner | `payouts_run_id_payout_id_currency_key` index scan | 0.060 | 3 | 0 |

The ordered unique index lets PostgreSQL stop after finding the first 25 matching rows. The sequential plan read the relation and selected those rows with a top-N sort. Each figure comes from one warmed plan execution. This comparison measures the effect of an existing index path on this limited read. The reconciliation jobs remain the largest measured latency.

The full plans and unrounded observations are in [benchmark-10k.json](benchmark-10k.json). End-to-end numbers above are the baseline recorded before the payout-aggregation change below.

### Payout aggregation before and after

After seeing the newly published large snapshot estimated at one row and planned with a nested-loop join, the application changed from separate provider and bank grouping plus a join to one payout/currency grouping with filtered aggregates. The filtered bank count still prevents an ambiguous group from becoming a bank match.

The comparison cloned the 10,000-event base snapshot membership in a rollback-only transaction and ran the read-only SELECT portions of both exact queries on that same fresh snapshot. Both returned 9,992 rows with identical SHA-256 of sorted tuples. One normal read warmed each query before EXPLAIN ANALYZE. The new query was measured first.

| SQL version | Observed top-level plan | Execution time |
|---|---|---:|
| Two aggregates, then join | Merge Join | 118.306 ms |
| Single aggregate with FILTER | Subquery Scan | 73.357 ms |

These times cover the payout SELECT only, with the untimed result checks and stored payout/case writes outside the measurement. The SQL, parameters and full plans are in [benchmark-aggregate-comparison.json](benchmark-aggregate-comparison.json).

## Larger workloads

The pre-change run staged all 100,000 events, 99,993 orders and 99,993 bank rows. Its first reconciliation attempt spent over three minutes in the payout statement and was cancelled. The worker retried and completed the base run. The harness then verified S104's 50,000-paise baseline and staged the adjustment. The adjusted run was stopped while still executing case generation after more than two minutes in that statement, so this size has no completed end-to-end benchmark.

The original payout plan for the fresh 100,000-event snapshot estimated one row per source and selected a nested loop. A later non-executing case-generation plan, captured after planner statistics caught up, estimated roughly 298,000 membership rows and chose hash joins for the main comparisons. That later plan did not measure the running statement or establish the case-generation bottleneck.

The one-million-event command is provided for reproducibility. That workload was not processed. The aggregation comparison validates the new payout SQL on the measured 10,000-event data. The larger workload still needs a full post-change run.
