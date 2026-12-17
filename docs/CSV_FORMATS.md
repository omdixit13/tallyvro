# Canonical CSV version 1

Submit UTF-8 or UTF-8 with BOM, comma-delimited, with a header. Header order is flexible. Each listed column must appear exactly once. Quotes and multiline quoted fields follow Python's standard CSV dialect. File limit is 256 MiB. Send schema_version=1.

| Source | Header columns | Fields accepting an empty string |
| --- | --- | --- |
| orders | merchant_ref, order_id, ordered_at, amount_minor, currency, status | None |
| events | merchant_ref, event_id, event_type, payment_id, order_id, related_event_id, payout_id, occurred_at, amount_minor, currency | payment_id, order_id, related_event_id, payout_id |
| bank | merchant_ref, bank_entry_id, booked_at, amount_minor, currency, payout_reference, bank_reference | payout_reference |

The maximum field length is 64 characters, with 128 for bank_reference. Null bytes are invalid. Empty optional fields become SQL or JSON nulls. ID strings are preserved as written, including leading zeroes. The merchant reference must exactly match the merchant being imported into.

Dates use `YYYY-MM-DDTHH:MM:SS[.fraction](Z|±HH:MM)`. Up to six fractional digits are accepted. UTC normalization happens before duplicate comparison. All input amounts are integral paise in signed decimal text, capped at 1 trillion paise in magnitude. INR is the only accepted currency. For adapters starting from major units, parse with Decimal, multiply by 100, and reject values with more than two fractional digits before issuing the canonical CSV.

Orders and bank credits must be positive. Order statuses are PAID, PENDING, CANCELLED, and REFUNDED. Captures are positive and require a payment ID. Refunds and fees are negative. Adjustments are signed and nonzero. Events without an order or payout reference can remain visible for investigation.

Each parsed row retains its raw fields, outcome, logical record number, and physical line span. The header is logical record 1. A file-level parsing error prevents publication. Its original remains stored for diagnosis.

A matching SHA-256 under the same merchant and source reuses the original import. Different files can observe the same business ID. A normalized equal row is DUPLICATE. A differing row is CONFLICT and never replaces the canonical version. Publishing with conflicts, invalid rows, or a missing file source needs explicit acceptance and a review note.

To map a new export, write an adapter that maps provider IDs and event types, splits movements only where the source provides the component amounts, converts timezone-aware dates and minor units, and verifies settlement totals against independent examples. If a feed reports a net amount, map either the distinct signed components or the net movement once. The bundled format has its own stable interpretation.

See the fixture files in `backend/demo/`.
