from alembic import op

revision = "0002_import_keys"
down_revision = "0001_core"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE import_keys (
        merchant_id bigint NOT NULL REFERENCES merchants,
        key varchar(120) NOT NULL,
        import_id bigint NOT NULL REFERENCES imports,
        PRIMARY KEY (merchant_id,key)
    )""")
    op.execute("""CREATE INDEX import_jobs_payload_idx ON jobs (merchant_id,(payload->>'import_id'))
        WHERE kind='IMPORT'""")
    op.execute("CREATE INDEX records_payout_idx ON records (merchant_id,source,payout_ref,occurred_at,id)")


def downgrade():
    op.execute("DROP INDEX records_payout_idx")
    op.execute("DROP INDEX import_jobs_payload_idx")
    op.execute("DROP TABLE import_keys")
