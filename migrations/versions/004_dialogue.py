"""Owner-scoped Wishu interaction history, separate from turn replay expiry."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade() -> None:
    op.execute(
        """ALTER TABLE turns
        ADD COLUMN modality text CHECK (modality IN ('TEXT','AUDIO','VOICE_DECISION')),
        ADD COLUMN locale text CHECK (locale IN ('en','hi','te')),
        ADD COLUMN original_text text CHECK (char_length(original_text)<=4000),
        ADD COLUMN provider_transcript text CHECK (char_length(provider_transcript)<=4000),
        ADD COLUMN corrected_text text CHECK (char_length(corrected_text)<=4000),
        ADD COLUMN response_text text CHECK (char_length(response_text)<=4000),
        ADD COLUMN context_ref jsonb CHECK (jsonb_typeof(context_ref)='object'),
        ADD COLUMN history_deleted_at timestamptz,
        ADD COLUMN history_expires_at timestamptz"""
    )
    op.execute(
        """CREATE INDEX turns_owner_history ON turns(actor_id,created_at DESC,id DESC)
           WHERE history_expires_at IS NOT NULL AND history_deleted_at IS NULL"""
    )


def downgrade() -> None:
    op.execute("DROP INDEX turns_owner_history")
    op.execute(
        """ALTER TABLE turns DROP COLUMN modality, DROP COLUMN locale, DROP COLUMN original_text,
        DROP COLUMN provider_transcript, DROP COLUMN corrected_text, DROP COLUMN response_text,
        DROP COLUMN context_ref, DROP COLUMN history_deleted_at, DROP COLUMN history_expires_at"""
    )
