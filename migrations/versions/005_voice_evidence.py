"""Proposal-bound review challenges and private, bounded evidence in turns."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade() -> None:
    op.execute("ALTER TABLE proposals ADD COLUMN voice_review jsonb CHECK(jsonb_typeof(voice_review)='object')")
    op.execute("DROP TRIGGER proposal_payload ON proposals")
    op.execute(
        """CREATE TRIGGER proposal_payload BEFORE UPDATE ON proposals FOR EACH ROW
        EXECUTE FUNCTION immutable_fields('state','execution_outcome','updated_at','voice_review')"""
    )
    op.execute(
        """ALTER TABLE turns
        ADD COLUMN voice_audio bytea,
        ADD COLUMN voice_sha256 text CHECK(voice_sha256 ~ '^[0-9a-f]{64}$'),
        ADD COLUMN voice_mime text,
        ADD COLUMN voice_session_id uuid REFERENCES sessions,
        ADD COLUMN voice_action_key text,
        ADD COLUMN voice_metadata jsonb CHECK(jsonb_typeof(voice_metadata)='object'),
        ADD COLUMN voice_expires_at timestamptz,
        ADD CONSTRAINT bounded_voice_evidence CHECK(voice_audio IS NULL OR
          (modality='VOICE_DECISION' AND octet_length(voice_audio) BETWEEN 1 AND 1048576
           AND voice_sha256 IS NOT NULL AND voice_mime IS NOT NULL AND voice_session_id IS NOT NULL
           AND voice_action_key IS NOT NULL AND voice_expires_at IS NOT NULL))"""
    )
    op.execute("CREATE UNIQUE INDEX voice_attempt_key ON turns(actor_id,voice_action_key) WHERE voice_action_key IS NOT NULL")
    op.execute("CREATE INDEX voice_duplicate ON turns(actor_id,voice_sha256) WHERE voice_sha256 IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX voice_duplicate")
    op.execute("DROP INDEX voice_attempt_key")
    op.execute(
        """ALTER TABLE turns DROP CONSTRAINT bounded_voice_evidence, DROP COLUMN voice_audio,
        DROP COLUMN voice_sha256, DROP COLUMN voice_mime, DROP COLUMN voice_session_id,
        DROP COLUMN voice_action_key, DROP COLUMN voice_metadata, DROP COLUMN voice_expires_at"""
    )
    op.execute("DROP TRIGGER proposal_payload ON proposals")
    op.execute("ALTER TABLE proposals DROP COLUMN voice_review")
    op.execute(
        """CREATE TRIGGER proposal_payload BEFORE UPDATE ON proposals FOR EACH ROW
        EXECUTE FUNCTION immutable_fields('state','execution_outcome','updated_at')"""
    )
