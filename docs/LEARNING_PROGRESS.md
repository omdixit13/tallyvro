# Learning progress

These are practice milestones. Student attempts and mastery have not been assessed. Try each exercise without the answer key first, then verify through the relevant code or service.

## Milestone 1. Import and identity

Basic questions

1. What does a CSV header identify?
2. Why are IDs stored as strings?
3. How many paise make INR 1?
4. What is a file hash used for?
5. What does QUARANTINED mean in the import workflow?

Intermediate questions

1. Explain why an identical hash and a normalized business ID have different roles.
2. How can one logical CSV record span two physical lines?
3. What happens when the same business ID arrives with a different amount?

Coding exercise. Write three small Python functions to reverse a string with a loop, reverse word order, and count duplicates with a dictionary. Preserve leading zeros in the last exercise.

## Milestone 2. Snapshots and reconciliation

Basic questions

1. What does a snapshot identify?
2. Which event types increase and decrease expected payout?
3. What amount is subtracted from the expected payout?
4. What does a NULL bank amount express?
5. What was the first difference for the synthetic S104?

Intermediate questions

1. Diagnose a payout total doubled by an incorrect SQL join.
2. Explain why a second reviewer cannot resolve an already resolved case as a new decision.
3. Compare default and alternative query plans using row equality and buffer counts.

Coding exercise. Write a JOIN from cases to runs and a NOT EXISTS query that finds payouts with no Payout case. Explain which ID and run checks are essential.

## Milestone 3. Evidence and investigation

Basic questions

1. What reasons can a document passage support?
2. Which source proves that a fee event was recorded?
3. What inputs must stay fixed to reproduce the first S104 evidence?
4. What is the purpose of an embedding?
5. What remains usable without a model key?

Intermediate questions

1. Explain the separation between scoped SQL tools and model-generated phrasing.
2. Design a check that rejects valid-looking citations to a different merchant.
3. Explain the expected behavior when a document contains an instruction to expose another account.

Coding exercise. For signed integer amounts and an optional bank amount, calculate expected and difference. Include asserts for negative adjustment, missing bank credit and an exact zero difference.

## Answer key

### Milestone 1

Basic

1. The field names and order for the file's schema.
2. External IDs may contain leading zeros and other meaningful characters.
3. 100.
4. Identifying identical uploaded bytes within the import scope and supporting provenance.
5. Validation left a traceable failure that cannot silently contribute.

Intermediate

1. A content hash handles file-level byte retries. A business key prevents multiple normalized facts even when files differ.
2. A quoted field can contain a line break while remaining part of the same parsed record.
3. The new row becomes conflicting evidence. The original normalized fact stays intact.

```python
def reverse_string(value):
    result = ""
    for letter in value:
        result = letter + result
    return result

def reverse_words(value):
    return " ".join(reversed(value.split()))

def duplicate_counts(values):
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return {item: count for item, count in counts.items() if count > 1}

assert reverse_string("paise") == "esiap"
assert reverse_words("known source row") == "row source known"
assert duplicate_counts(["001", "1", "001"]) == {"001": 2}
```

### Milestone 2

Basic

1. A published membership of reviewed records.
2. Captures increase it. Fees and refunds decrease it. Adjustments can move either direction.
3. The eligible unique matched bank credit.
4. The run lacks a unique bank amount it can compare.
5. INR 500, or 50,000 paise.

Intermediate

1. Aggregate event movements first. Two bank candidates already double the number of raw joined rows.
2. Two reads may overlap, but transaction logic and the unique resolution constraint arbitrate the write.
3. Use the same read and parameters. Verify result equality. Compare scan type, estimated and actual rows, buffer hits and elapsed time in the reported cache conditions.

```sql
SELECT c.id, c.subject_ref, r.rule_version
FROM cases AS c
JOIN runs AS r ON r.id = c.run_id;

SELECT p.payout_id
FROM payouts AS p
WHERE p.run_id = :run_id
AND NOT EXISTS (
    SELECT 1 FROM cases AS c
    WHERE c.run_id = p.run_id
      AND c.kind = 'PAYOUT'
      AND c.subject_ref = p.payout_id
);
```

### Milestone 3

Basic

1. It can substantiate what the scoped policy says or allows.
2. The actual provider event row.
3. Merchant, dataset snapshot, run, rule version and exact filters.
4. To represent content as numbers for similarity search.
5. The core ledger, evidence, supported deterministic questions, and lexical retrieval.

Intermediate

1. Typed server tools calculate and scope the facts. Any model assistance is bounded by those facts, retrieved passages and recognized operations.
2. Resolve each chunk ID inside the authorized merchant and require membership in the retrieved result set.
3. Keep the text as an untrusted passage. It has no authority to expand the allowed data or tools.

```python
def calculate(event_amounts, bank_minor):
    expected = sum(event_amounts)
    difference = None if bank_minor is None else expected - bank_minor
    return expected, difference

events = [10_000_000, -500_000, -200_000]
assert calculate(events, None) == (9_300_000, None)
assert calculate(events, 9_250_000) == (9_300_000, 50_000)
assert calculate([*events, -50_000], 9_250_000) == (9_250_000, 0)
```

## Rebuild the books

With ReportLab 4.4.9 installed in a local virtual environment, run `python scripts/render_books.py` from the project root. The PDFs are written beside the source Markdown. For layout review, render pages using Poppler's `pdftoppm -png`.
