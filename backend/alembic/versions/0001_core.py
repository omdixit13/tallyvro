from pathlib import Path

from alembic import op

revision = "0001_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    schema = Path(__file__).with_name("core.sql").read_text(encoding="utf-8")
    for statement in schema.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    op.execute("""
        DROP TABLE evidence, case_notes, cases, payouts, runs, snapshot_records, snapshot_imports,
        snapshots, staged_rows, records, jobs, imports, audit, login_limits, sessions,
        merchants, users
    """)

