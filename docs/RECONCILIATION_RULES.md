# Reconciliation rules 1.0.0

Orders classified PAID or REFUNDED require a capture. Unknown order IDs, multiple captures for an order, repeated captured payment IDs, and amount differences each create review cases. Duplicate and conflicting observations create import cases. Missing payout assignments also surface as cases.

For each payout reference and currency, sum signed canonical provider events in that snapshot. A capture increases the balance. Refunds and fees reduce it. An adjustment may do either. The expected payout excludes the separate order amount. A uniquely referenced bank credit is usable once per run. A different amount yields DIFFERENCE, no credit yields UNMATCHED, and several credits sharing the reference yield AMBIGUOUS. An accepted incomplete snapshot marks otherwise unique or missing matches INCOMPLETE_DATA. Bank-only records create cases.

The difference convention is expected minus observed. An absent bank credit has an unknown difference. Overview difference sums observed differences only. Unmatched describes the snapshot; transaction due dates are outside the rule set.

S104 starts at `10,000,000 - 500,000 - 200,000 = 9,300,000` paise, versus `9,250,000` paise in the bank. The resulting 50,000 paise is unexplained. The later synthetic event A001 lowers the expected payout by 50,000 paise in the later snapshot. The original source membership remains unchanged.

Use [CSV contracts](CSV_FORMATS.md) to prepare inputs and [evidence documentation](EVIDENCE_AND_RAG.md) to trace the result.
