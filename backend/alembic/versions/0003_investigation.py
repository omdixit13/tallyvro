from alembic import op

revision = "0003_investigation"
down_revision = "0002_import_keys"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE document_versions (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        merchant_id bigint NOT NULL REFERENCES merchants,
        uploaded_by bigint NOT NULL REFERENCES users,
        job_id bigint REFERENCES jobs UNIQUE,
        title varchar(160) NOT NULL,
        version integer NOT NULL CHECK(version>0),
        original_name varchar(255) NOT NULL,
        storage_key uuid NOT NULL UNIQUE,
        format varchar(4) NOT NULL CHECK(format IN ('txt','md','pdf')),
        sha256 char(64) NOT NULL,
        source_type varchar(30) NOT NULL CHECK(source_type IN ('FICTIONAL_DEMO_POLICY','USER_PROVIDED')),
        effective_from date NOT NULL,
        status varchar(10) NOT NULL DEFAULT 'QUEUED' CHECK(status IN ('QUEUED','INDEXED','FAILED')),
        embedding_status varchar(12) NOT NULL DEFAULT 'DISABLED'
            CHECK(embedding_status IN ('DISABLED','SKIPPED','FAILED','INDEXED')),
        error text,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(merchant_id,title,version),
        UNIQUE(merchant_id,title,effective_from,sha256,source_type)
    )""")
    op.execute("""CREATE TABLE document_chunks (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        document_version_id bigint NOT NULL REFERENCES document_versions ON DELETE CASCADE,
        ordinal integer NOT NULL CHECK(ordinal>0),
        locator varchar(200) NOT NULL,
        content text NOT NULL CHECK(length(content) BETWEEN 1 AND 1800),
        search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
        UNIQUE(document_version_id,ordinal)
    )""")
    op.execute("CREATE INDEX chunks_search_idx ON document_chunks USING gin(search_vector)")
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name='vector') THEN
        CREATE EXTENSION IF NOT EXISTS vector;
        CREATE TABLE document_embeddings (
            chunk_id bigint NOT NULL REFERENCES document_chunks ON DELETE CASCADE,
            model varchar(120) NOT NULL,
            embedding vector(512) NOT NULL,
            PRIMARY KEY(chunk_id,model)
        );
      END IF;
    END $$""")
    op.execute("""CREATE TABLE conversations (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        merchant_id bigint NOT NULL REFERENCES merchants,
        user_id bigint NOT NULL REFERENCES users,
        snapshot_id bigint NOT NULL REFERENCES snapshots,
        run_id bigint REFERENCES runs,
        compare_snapshot_id bigint REFERENCES snapshots,
        compare_run_id bigint REFERENCES runs,
        payout_id varchar(120),
        timezone varchar(30) NOT NULL DEFAULT 'Asia/Kolkata',
        context jsonb NOT NULL DEFAULT '{}',
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE investigation_messages (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        conversation_id bigint NOT NULL REFERENCES conversations,
        question varchar(600) NOT NULL,
        response jsonb NOT NULL,
        evidence_id bigint REFERENCES evidence,
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX investigation_messages_conversation_idx ON investigation_messages (conversation_id,id DESC)")


def downgrade():
    op.execute("DROP TABLE investigation_messages")
    op.execute("DROP TABLE conversations")
    op.execute("DROP TABLE IF EXISTS document_embeddings")
    op.execute("DROP TABLE document_chunks")
    op.execute("DROP TABLE document_versions")
