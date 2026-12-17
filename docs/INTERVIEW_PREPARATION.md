# Interview preparation

## 30-second introduction

I built a portfolio reconciliation workspace that ingests three provider-neutral CSV streams and explains differences between provider payouts and bank credits. TALLYVRO keeps the original files, validates and deduplicates business records, and reconciles a specific published snapshot. I can trace the synthetic S104 difference to the exact inputs, show how a later adjustment closes it, and reopen the first result. PostgreSQL handles the durable jobs, constraints and run history.

Use “I built” after you can explain and modify the main paths. State that implementation help came from Codex if asked about authorship.

## Three-minute demo

| Time | Action |
|---|---|
| 0:00-0:30 | Log in and identify the SYNTHETIC DEMO merchant. Explain how orders, events and credits differ. |
| 0:30-1:10 | Open initial S104. Walk through INR 100,000 minus INR 5,000 minus INR 2,000, then compare with the INR 92,500 bank credit. |
| 1:10-1:45 | Open the fee and bank rows. Explain why a hypothetical policy cannot prove a transaction took place. |
| 1:45-2:15 | Open the later run, cite the INR -500 adjustment, and reopen the first run to prove its original result persists. |
| 2:15-3:00 | Show a case timeline or evidence export, then state actual measured scope and known limitations. |

## Ten-minute walkthrough

1. **One minute.** Define reconciliation and the first release's scope. Explain why opaque IDs, currency codes and integer minor units matter.
2. **Two minutes.** Trace an import from uploaded bytes to hash, validation outcomes and normalized business keys.
3. **Two minutes.** Explain snapshot membership, information visible before publication, and worker claims with leases.
4. **Two minutes.** Walk through the signed aggregate, explicit bank references, the duplicate candidate guard, and the regression for a multiplied join.
5. **One minute.** Show merchant scoping and concurrency around a case resolution.
6. **One minute.** Separate deterministic results, lexical citations and optional LLM behavior.
7. **One minute.** Discuss verification and the largest workload actually run, citing the benchmark report.

## Resume bullets

- Implemented payment reconciliation from canonical order, provider-event and bank-credit CSVs using FastAPI and PostgreSQL.
- Added historical snapshots, exact minor-unit calculations and source-row provenance to reproduce reconciliation results across subsequent imports.
- Built durable background processing and case investigation with session-scoped access and audit records.

Use timings and throughput from a checked-in benchmark result only. Include the environment and dataset size when discussing a measurement. The S104 amount is a synthetic example.

## Alternatives and trade-offs

| Question | Points to discuss |
|---|---|
| Why PostgreSQL jobs for the first release? | Existing storage, transactional job rows, simple deployment, and contention risks as volume grows. |
| Why explicit payout references? | They lower false match risk. Amount/date similarity can produce candidates for human review. |
| Why one normalized record table? | Shared provenance and uniqueness rules simplify snapshots. Type-specific tables would impose stronger field constraints with more joins. |
| Why keep both raw and normalized values? | Original evidence survives formatting and validation changes. Retention, privacy and storage cost need a policy. |
| Why store evidence per historical calculation? | It establishes reproducible scope and result. Bounded pages and query-based membership avoid enormous responses. |
| Why keep the model away from arbitrary SQL? | Narrow query parameters and server ownership checks preserve authorization and make results testable. |
| How would you scale a large statement? | Measure row staging, indexes, disk and WAL first. Partition the upload workload deliberately and preserve audit semantics. |

## Contribution log

| Activity | Recorded contribution |
|---|---|
| Product brief and acceptance criteria | Om supplied the workflow, exact S104 scenario, technical constraints and academic goals. |
| Implementation and authoring | Codex drafted project code, verification tools, learning material and diagrams during this session. |
| Review, exercises and walkthrough | Om's independent attempts and mastery have yet to be recorded. Use the answer key after attempting the milestones. |
