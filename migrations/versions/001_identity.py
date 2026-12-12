"""C1 identity and telemetry."""
from pathlib import Path
from alembic import op

revision="001"
down_revision=None

def upgrade()->None:
    path=Path(__file__).resolve().parents[2]/"backend/adapters/schema.sql"
    op.get_bind().exec_driver_sql(path.read_text())
    for table in ("localities","users","profiles","sessions","request_metrics"):
        op.execute(f"ALTER TABLE {table} ADD created_at timestamptz NOT NULL DEFAULT clock_timestamp(), ADD updated_at timestamptz NOT NULL DEFAULT clock_timestamp()")
    op.execute("CREATE INDEX metric_time ON request_metrics(created_at)")

def downgrade()->None:
    op.execute("DROP TABLE request_metrics,auth_attempts,sessions,profiles,users,localities")
