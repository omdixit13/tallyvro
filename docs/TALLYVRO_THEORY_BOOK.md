# TALLYVRO Theory Book

First-release learning edition | Om's engineering walkthrough

TALLYVRO reconciles order, provider and bank records for one merchant at a time. Start with the examples, attempt the exercises on paper, then open the Build Guide to trace the same concepts through the application.

## 01. Programs and Python

**Meaning and purpose.** A program is a set of instructions that transforms input into output. Python gives us a readable way to write those instructions for a machine.

**How it works.** A variable names a value. A type describes permitted operations. A loop repeats an operation. A function groups reusable steps and can return a result. An exception reports a failure along a separate control path.

```python
def total_amount(rows):
    total = 0
    for row in rows:
        amount = int(row["amount_minor"])
        total = total + amount
    return total
```

**Analogy and project example.** Think of a clerk walking through one register line at a time. TALLYVRO's importer walks through CSV records, converts text fields into typed values, and associates failures with the correct record number.

**Trade-off and common mistake.** Short code is useful when the conversion rule is obvious. A broad `except` that silently skips a line hides bad evidence. Catch expected validation failures and keep a reason.

**Exercise.** Reverse a string using a loop. Then reverse word order by splitting the string, moving through the words in reverse, and joining with spaces.

**Interview.** Why catch a conversion exception at row scope? Because the bad input belongs to one logical record. The importer can retain the failure and continue evaluating other rows.

## 02. HTTP, JSON and REST

**Meaning and purpose.** HTTP is a request-response protocol. JSON is a data format. REST-style endpoints represent resources such as merchants, jobs and snapshots.

**How it works.** The client sends a method, path, headers and sometimes a body. The API returns a status, headers and often JSON. Use GET to read, POST to create or initiate work, PATCH to change some fields, and DELETE where the lifecycle permits removal.

**Analogy and project example.** A counter clerk accepts a submission, issues a claim receipt and gives progress when the receipt is presented. `POST /api/v1/merchants/{id}/imports` starts work. `GET /api/v1/jobs/{id}` reads the durable status.

**Trade-off and common mistake.** Polling makes job progress easy to operate. Frequent polling wastes requests. Treat a successful acceptance response and a successful job outcome as separate facts.

**Exercise.** Draw the exact request and response order from the upload button to a staged import. Include the status check.

**Interview.** What does HTTP 409 express? The request conflicts with existing state, for example a retry key reused for a different payload.

## 03. Client and server

**Meaning and purpose.** The browser handles presentation and interaction. The server enforces access, rules and durable state. The database applies relational constraints.

**How it works.** React fetches the API with session credentials. FastAPI validates request data, opens a database transaction where needed, and serializes an authorized response. Background workers use PostgreSQL to coordinate tasks.

**Analogy and project example.** A bank app displays a balance from a controlled ledger. Likewise the TALLYVRO browser displays the server's amount and currency with formatted decimal places.

**Trade-off and common mistake.** A client may format and filter visible rows for convenience. A merchant filter in the browser provides zero access control by itself.

**Exercise.** Identify what each layer should check when the browser requests a payout ID from a merchant the user does not own.

**Interview.** Why validate a form twice? Browser checks improve feedback. Server checks govern the request even when someone sends it directly.

## 04. Relational tables and keys

**Meaning and purpose.** A relational table holds rows with a defined shape. A primary key identifies one row. A foreign key points to another row that must exist.

**How it works.** An import has many staged rows. A snapshot may include many imports, and the same import may appear in multiple snapshots. A membership table represents that many-to-many relationship.

**Analogy and project example.** A museum catalog assigns a number to an artifact, and each exhibit records which artifact numbers it includes. In TALLYVRO a normalized record has a database ID, and the snapshot membership table records where it contributes.

**Trade-off and common mistake.** Normalization avoids copying mutable facts between views. Joins require care. A provider's business ID is only unique within the documented merchant and source scope.

**Exercise.** Count duplicate event IDs using a dictionary, then explain which compound key PostgreSQL can protect against simultaneous writes.

**Interview.** Why use a generated ID and an opaque business ID? The generated key serves foreign keys and internal relationships. The source ID preserves externally meaningful identity.

## 05. SQL joins, aggregation and NULL

**Meaning and purpose.** A join relates rows. Aggregation summarizes a group. NULL expresses a missing value and requires explicit handling.

**How it works.** Join payout-level facts to payout-level facts. Aggregate signed provider movements before joining bank candidates. A raw one-to-many join can multiply movements by the number of candidates.

```sql
SELECT p.payout_id
FROM payouts AS p
WHERE p.run_id = :run_id
  AND NOT EXISTS (
      SELECT 1 FROM cases AS c
      WHERE c.run_id = p.run_id AND c.subject_ref = p.payout_id
  );
```

**Analogy and project example.** Two ticket stubs for the same dinner receipt do not buy two dinners. Two candidate bank credits should not multiply S104's captures or fees.

**Trade-off and common mistake.** Pre-aggregation makes cardinality visible. `SUM(DISTINCT amount)` can discard distinct movements with equal values. Compare missing amounts with `IS NULL`. Zero is a valid amount.

**Exercise.** Write a JOIN from cases to runs. Write a NOT EXISTS query for unmatched source references. Diagnose a join that doubles a payout with two candidates.

**Interview.** How would a window function help? `COUNT(*) OVER (PARTITION BY payout_ref)` can retain one row per candidate while annotating each with the group size.

## 06. Transactions and concurrency

**Meaning and purpose.** A transaction makes a group of database operations commit or roll back together. Concurrency means separate operations can overlap.

**How it works.** A snapshot becomes visible after its membership commits. A race occurs when two requests act on the same earlier state. A lock can serialize the critical section, and a uniqueness constraint independently guards the invariant.

**Analogy and project example.** Two cashiers see one item left. The sale must be reserved atomically. In TALLYVRO two reviewers may both see OPEN, but only one resolution should commit for a case.

**Trade-off and common mistake.** Long transactions hold resources. Pure application-side check-then-insert leaves a race between the read and write.

**Exercise.** Write a two-column schedule in which both reviewers read OPEN before either tries to resolve.

**Interview.** What does rollback do after a crash? It removes uncommitted changes so readers continue to see committed state. Files stored outside PostgreSQL require separate cleanup design.

## 07. Idempotency and retries

**Meaning and purpose.** Idempotency means a retry of the same operation has the same effect as the first request. This protects against lost responses and retry storms.

**How it works.** Scope an idempotency key to the authorized action and persist the normalized payload. Compare retries with that payload. For identical CSV bytes, hash the file and scope by merchant and source.

**Analogy and project example.** A receipt number links a replacement receipt to the same purchase. Renaming identical event bytes must point to the existing import.

**Trade-off and common mistake.** A content hash catches byte-identical inputs. Different line endings may yield a new file hash, so normalized business IDs still need a uniqueness guard.

**Exercise.** Explain how to handle a retry with the same job key and a different snapshot ID.

**Interview.** Why have both a file hash and business ID constraint? They address different scopes: import retries and duplicated financial facts.

## 08. Indexes and query plans

**Meaning and purpose.** An index organizes values so the database can find rows without scanning an entire table. A query plan describes the steps the planner chooses.

**How it works.** The index on `(run_id, status, payout_id)` helps locate a slice of payouts with an ordered result. PostgreSQL may choose a sequential scan when the table is small or the predicate matches much of it.

**Analogy and project example.** A library shelf indexed by category then title suits a title-ordered list within a category. A payout table asks for a particular run and status.

**Trade-off and common mistake.** Indexes cost disk and write maintenance. EXPLAIN ANALYZE executes the query. Compare representative read queries, result equality and cache conditions before drawing conclusions.

**Exercise.** Compare query plans with the default planner and with index access disabled in a benchmark transaction. Identify rows read, timing and buffer hits.

**Interview.** Why can an indexed plan be slower? Traversal plus many scattered heap reads can cost more than a contiguous scan.

## 09. CSV ingestion and batching

**Meaning and purpose.** CSV encodes records in delimited text. Batching caps how much work a process holds in memory at once.

**How it works.** Validate the header, stream logical records, and preserve raw fields and error outcomes. A quoted field can span physical lines. Keep both logical record numbers and line bounds.

**Analogy and project example.** One parcel may span two lines in a courier register. TALLYVRO keeps the original file and SHA-256, then shows the logical row and physical bounds needed to locate the evidence.

**Trade-off and common mistake.** Larger batches lower database round trips but raise memory and rollback cost. Splitting on commas breaks quoted text.

**Exercise.** Create a two-record CSV whose first quoted value spans two physical lines. Identify both logical records and their line ranges.

**Interview.** Why quarantine a bad row? It preserves accountability and allows an explicitly reviewed incomplete dataset to be used.

## 10. Monetary precision and currency

**Meaning and purpose.** A minor unit is the smallest supported unit used for arithmetic. One INR equals 100 paise.

**How it works.** Store integer paise with INR. Convert external decimal strings using `Decimal` and reject excess precision at the adapter boundary. Use integer arithmetic for totals and keep currencies separate.

**Analogy and project example.** Counting paise avoids describing fractions of coins. S104's first difference is 50,000 paise, displayed as INR 500.00.

**Trade-off and common mistake.** A single supported exponent keeps the first release clear. Binary floats introduce representation error. Treating all currency codes as having two decimal places is unsafe.

**Exercise.** Convert INR 19.95 to minor units and describe how an adapter should handle INR 19.951.

**Interview.** When would Decimal still be useful? Parsing decimal source values, applying explicitly defined rounding rules, or calculating a percentage before conversion to integer minor units.

## 11. Reconciliation and provenance

**Meaning and purpose.** Reconciliation explains whether independent records agree. Provenance records which facts and rules led to a conclusion.

**How it works.** Add signed payout movements, match a unique explicit bank payout reference, then compute expected less bank. Record the snapshot, run, rules and source identifiers so the answer can be reproduced.

**Analogy and project example.** A drawer audit compares a calculated total against a counted deposit. For S104, INR 100,000 minus INR 5,000 minus INR 2,000 gives INR 93,000. The INR 92,500 bank credit leaves INR 500 unexplained until a later snapshot includes an INR -500 adjustment.

**Trade-off and common mistake.** Strict matching reduces false matches. A genuine unresolved difference should remain visible. A fictional policy permitting a fee cannot prove a specific fee transaction occurred.

**Exercise.** Add another INR -200 event and compute the difference if the bank credit is still INR 92,500.

**Interview.** Why preserve the old snapshot? It allows a reviewer to reproduce the prior answer from the information available then.

## 12. Background jobs

**Meaning and purpose.** A job is a durable record of work that can outlive an HTTP request. A lease grants one worker temporary ownership.

**How it works.** A worker claims an available row using a short transaction, processes it, and publishes an outcome. An expired claim can be reclaimed under bounded retry rules.

**Analogy and project example.** An uncollected maintenance ticket returns to the queue when the assigned worker stops checking in. TALLYVRO stores the import and reconciliation status in PostgreSQL.

**Trade-off and common mistake.** Database queues suit small deployments. Heavy workloads may need separate coordination. A worker that resumes after losing its lease must be prevented from overwriting the new owner's outcome.

**Exercise.** Trace what the browser sees if a worker stops halfway through staging.

**Interview.** Does a lease guarantee exactly-once processing? A lease supports recovery. Idempotent effects, claim ownership checks and atomic completion protect the outcome when attempts overlap.

## 13. Authentication and authorization

**Meaning and purpose.** Authentication establishes who is making a request. Authorization checks whether that identity may perform an operation.

**How it works.** A password verifier compares a submitted credential with a stored password hash. A server-managed session connects an opaque cookie to a user. Each scoped query checks ownership before returning financial data.

**Analogy and project example.** A campus ID identifies you. A lab access list decides whether your ID can open that room. An authenticated user can still be denied a document belonging to a different merchant.

**Trade-off and common mistake.** Server-side sessions make revocation straightforward and add a database lookup. Hiding a button does not protect the API.

**Exercise.** Explain how to test access to another merchant's evidence bundle through a direct request.

**Interview.** Why use a secure cookie in production? HTTPS and the Secure flag protect it from being sent over a plaintext connection. HttpOnly also limits ordinary JavaScript access.

## 14. LLMs, embeddings and RAG

**Meaning and purpose.** A large language model generates text. An embedding is a numeric representation used for similarity. Retrieval-augmented generation fetches selected source passages before an optional generation step.

**How it works.** Extract readable text, split it into chunks, search within authorized merchant and version boundaries, and pass a bounded set of relevant passages with deterministic facts. Full-text search scores words. Vector search can surface similar meanings.

**Analogy and project example.** A reviewer opens relevant manual pages before answering. A fee passage can establish what a fictional policy permits. Source event rows establish which fee was recorded.

**Trade-off and common mistake.** Smaller chunks improve focus but can lose exceptions. Uploads are untrusted data. A chunk containing an instruction to reveal a different merchant's records must remain a quoted passage.

**Exercise.** Split a five-section fictional policy by headings. Compare the expected lexical match for "processing fee" with the intended match for "charge for processing".

**Interview.** Why calculate outside the model? SQL and versioned rules can produce exact, repeatable values. The model receives restricted inputs and may assist with phrasing or supported intent selection.

## 15. Citations and evaluation

**Meaning and purpose.** A citation points to a real source passage. An evaluation compares output to independently defined expectations.

**How it works.** Verify citation IDs against retrieved, authorized chunks. Evaluate exact numeric fields, retrieval hit rate, citation validity and abstention separately. Record sample counts and measured latency.

**Analogy and project example.** An examiner checks your intermediate working and cited rule separately. The S104 adjustment must appear as evidence in the later calculation. A missing document should yield an explicit gap.

**Trade-off and common mistake.** A small evaluation suite catches known regressions. A passing aggregate score cannot establish correctness outside those examples.

**Exercise.** Write one expected-answer fixture for a valid policy citation and one for a wrong-merchant citation.

**Interview.** How do you grade an unexplained difference? Check the integer, the source rows and the abstention from inventing a cause.

## 16. Testing, Git, Docker and deployment

**Meaning and purpose.** Tests compare code behavior with expected outcomes. Git records code changes. A Docker image bundles a runnable service environment, and Compose coordinates local services.

**How it works.** Exercise pure rules with unit tests, SQL behavior with a real database, and user journeys through a browser. Git tracks reviewable changes. Compose mounts data and starts PostgreSQL, the API, the worker and the frontend.

**Analogy and project example.** A lab recipe lists equipment and a way to confirm the result. TALLYVRO's clean migration, demo and benchmark commands are a reproducible lab procedure.

**Trade-off and common mistake.** Tests and containers make reproduction easier. Deployed systems also need HTTPS, secrets, backup and restore practice. Avoid treating a live provider call as a requirement for deterministic tests.

**Exercise.** Write down which artifacts must survive a restart to reproduce historical S104 evidence. Then outline a clean database restore exercise.

**Interview.** What evidence supports a claim that a feature works? Name the environment, input, verification command, expected outcome, observed result, and known gaps.
