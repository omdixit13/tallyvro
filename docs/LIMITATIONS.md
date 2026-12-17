# Known limitations

- Canonical CSV v1 and INR only. A provider-specific adapter requires its own mapping and fixtures.
- Explicit payout references drive automatic matching. Ambiguous bank credits appear as evidence for review. Manual allocation of a shared credit, matching by date/amount similarity, and cross-currency settlement are outside the current rules.
- The demo uses one owner per merchant. The concurrency mechanism supports competing requests, while shared membership management is outside the current release.
- Queue progress shows state transitions and final processed counts. Import writes are batched but the transaction stays open until staging finishes.
- The optional provider integration requires a configured key. Review the test results for measured lexical behavior and the scope of provider verification.
- OpenAI response generation is limited to structured interpretation and citation selection. TALLYVRO renders financial explanations and arithmetic itself.
- The canonical input retains one immutable normalized version of each business ID. Conflicts require source correction or a fresh merchant workspace, and remain visible in import history.
- Review benchmark results before making dataset-scale or performance claims.
