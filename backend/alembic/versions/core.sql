CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email varchar(254) NOT NULL UNIQUE,
    password_hash text NOT NULL
);
CREATE TABLE merchants (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES users,
    ref varchar(64) NOT NULL,
    name varchar(120) NOT NULL,
    source_label text NOT NULL CHECK (source_label IN ('SYNTHETIC_DEMO','USER_PROVIDED','TEST_MODE')),
    UNIQUE (owner_id, ref)
);
CREATE TABLE sessions (
    token_hash char(64) PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE login_limits (
    bucket char(64) PRIMARY KEY,
    window_start timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 1
);
CREATE TABLE audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id bigint NOT NULL REFERENCES merchants,
    actor_id bigint NOT NULL REFERENCES users,
    action text NOT NULL,
    details jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE imports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id bigint NOT NULL REFERENCES merchants,
    uploader_id bigint NOT NULL REFERENCES users,
    source text NOT NULL CHECK (source IN ('orders','events','bank')),
    filename varchar(255) NOT NULL,
    storage_name text NOT NULL UNIQUE,
    sha256 char(64) NOT NULL,
    schema_version integer NOT NULL CHECK (schema_version=1),
    status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','STAGED','FAILED')),
    total_rows integer NOT NULL DEFAULT 0,
    invalid_rows integer NOT NULL DEFAULT 0,
    duplicate_rows integer NOT NULL DEFAULT 0,
    conflict_rows integer NOT NULL DEFAULT 0,
    file_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (merchant_id, source, sha256)
);
CREATE TABLE jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id bigint NOT NULL REFERENCES merchants,
    kind text NOT NULL CHECK (kind IN ('IMPORT','RECONCILE','DOCUMENT')),
    idempotency_key varchar(120),
    payload jsonb NOT NULL,
    result jsonb,
    state text NOT NULL DEFAULT 'QUEUED' CHECK (state IN ('QUEUED','RUNNING','SUCCEEDED','FAILED')),
    attempts integer NOT NULL DEFAULT 0,
    processed integer NOT NULL DEFAULT 0,
    total integer,
    started_at timestamptz,
    finished_at timestamptz,
    lease_until timestamptz,
    claim_token text,
    error_code text,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (merchant_id, kind, idempotency_key)
);
CREATE INDEX jobs_claim_idx ON jobs (state, id) WHERE state IN ('QUEUED','RUNNING');
CREATE TABLE records (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id bigint NOT NULL REFERENCES merchants,
    source text NOT NULL CHECK (source IN ('orders','events','bank')),
    business_id varchar(64) NOT NULL,
    occurred_at timestamptz NOT NULL,
    amount_minor bigint NOT NULL,
    currency char(3) NOT NULL CHECK (currency='INR'),
    payout_ref varchar(64),
    payload jsonb NOT NULL,
    import_id bigint NOT NULL REFERENCES imports,
    row_number integer NOT NULL,
    UNIQUE (merchant_id, source, business_id)
);
CREATE TABLE staged_rows (
    import_id bigint NOT NULL REFERENCES imports,
    row_number integer NOT NULL,
    line_start integer NOT NULL,
    line_end integer NOT NULL,
    raw jsonb NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('VALID','INVALID','DUPLICATE','CONFLICT')),
    error text,
    record_id bigint REFERENCES records,
    PRIMARY KEY (import_id, row_number)
);
CREATE INDEX staged_problem_idx ON staged_rows (import_id,row_number) WHERE outcome <> 'VALID';
CREATE TABLE snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id bigint NOT NULL REFERENCES merchants,
    label varchar(120) NOT NULL,
    source_label text NOT NULL CHECK (source_label IN ('SYNTHETIC_DEMO','USER_PROVIDED','TEST_MODE')),
    incomplete boolean NOT NULL,
    review_note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (merchant_id,label)
);
CREATE TABLE snapshot_imports (
    snapshot_id bigint NOT NULL REFERENCES snapshots,
    import_id bigint NOT NULL REFERENCES imports,
    PRIMARY KEY (snapshot_id,import_id)
);
CREATE TABLE snapshot_records (
    snapshot_id bigint NOT NULL REFERENCES snapshots,
    record_id bigint NOT NULL REFERENCES records,
    import_id bigint NOT NULL,
    row_number integer NOT NULL,
    PRIMARY KEY (snapshot_id,record_id),
    FOREIGN KEY (import_id,row_number) REFERENCES staged_rows
);
CREATE TABLE runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL REFERENCES snapshots,
    rule_version varchar(20) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (snapshot_id,rule_version)
);
CREATE TABLE payouts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id bigint NOT NULL REFERENCES runs,
    payout_id varchar(64) NOT NULL,
    currency char(3) NOT NULL CHECK (currency='INR'),
    expected_minor bigint NOT NULL,
    bank_minor bigint,
    difference_minor bigint,
    status text NOT NULL CHECK (status IN ('MATCHED','DIFFERENCE','UNMATCHED','AMBIGUOUS','INCOMPLETE_DATA','REVIEW_REQUIRED')),
    rationale text NOT NULL,
    event_at timestamptz NOT NULL,
    bank_record_id bigint REFERENCES records,
    UNIQUE (run_id,payout_id,currency),
    UNIQUE (run_id,bank_record_id)
);
CREATE INDEX payouts_run_status_idx ON payouts (run_id,status,payout_id);
CREATE TABLE cases (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id bigint NOT NULL REFERENCES runs,
    kind text NOT NULL,
    subject_ref varchar(128) NOT NULL,
    status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','RESOLVED')),
    summary text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id,kind,subject_ref)
);
CREATE TABLE case_notes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id bigint NOT NULL REFERENCES cases,
    actor_id bigint NOT NULL REFERENCES users,
    kind text NOT NULL CHECK (kind IN ('NOTE','RESOLUTION')),
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX case_notes_case_idx ON case_notes (case_id,id);
CREATE UNIQUE INDEX one_case_resolution ON case_notes (case_id) WHERE kind='RESOLUTION';
CREATE TABLE evidence (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id bigint NOT NULL REFERENCES runs,
    calculation varchar(100) NOT NULL,
    filters jsonb NOT NULL,
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
