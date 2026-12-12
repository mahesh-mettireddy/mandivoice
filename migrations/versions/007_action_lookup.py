"""Index durable owner-scoped action history without changing replay identity."""
from alembic import op

revision = "007"
down_revision = "006"


def upgrade() -> None:
    op.create_index("idempotency_actor_time", "idempotency", ["actor_id", "created_at", "key"])


def downgrade() -> None:
    op.drop_index("idempotency_actor_time", table_name="idempotency")
