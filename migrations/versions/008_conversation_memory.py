"""Add general PostgreSQL conversation memory on conversations and conversation_memory."""

from alembic import op

revision = "008"
down_revision = "007"


def upgrade() -> None:
    op.execute(
        """ALTER TABLE conversations
        ADD COLUMN IF NOT EXISTS memory_summary text CHECK (char_length(memory_summary) <= 2000),
        ADD COLUMN IF NOT EXISTS memory_state jsonb NOT NULL DEFAULT '{}'::jsonb
            CHECK (jsonb_typeof(memory_state) = 'object'),
        ADD COLUMN IF NOT EXISTS memory_updated_at timestamptz"""
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS conversation_memory (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            conversation_id uuid NOT NULL REFERENCES conversations ON DELETE CASCADE,
            actor_id uuid NOT NULL REFERENCES users,
            channel text NOT NULL CHECK (channel IN ('HTTP', 'LIVE', 'SYSTEM')),
            speaker text NOT NULL CHECK (speaker IN ('USER', 'ASSISTANT')),
            locale text CHECK (locale IN ('en', 'hi', 'te')),
            content text NOT NULL CHECK (char_length(content) BETWEEN 1 AND 4000),
            topic text CHECK (char_length(topic) <= 120),
            tool_calls jsonb CHECK (tool_calls IS NULL OR jsonb_typeof(tool_calls) = 'array'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            expires_at timestamptz NOT NULL
        )"""
    )
    op.execute(
        """CREATE INDEX IF NOT EXISTS memory_actor_recent
        ON conversation_memory(actor_id, created_at DESC, id DESC)"""
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS memory_actor_recent")
    op.execute("DROP TABLE IF EXISTS conversation_memory")
    op.execute(
        """ALTER TABLE conversations
        DROP COLUMN IF EXISTS memory_updated_at,
        DROP COLUMN IF EXISTS memory_state,
        DROP COLUMN IF EXISTS memory_summary"""
    )
