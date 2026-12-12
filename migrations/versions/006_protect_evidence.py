"""Restrict evidence mutation, retention and holds without introducing a queue or table."""

from hashlib import sha256

from alembic import op
from sqlalchemy import text

from adapters.evidence import protect, seal
from shared.core import canonical

revision = "006"
down_revision = "005"


def seal_existing() -> None:
    # Transactional migration. Abort before replacing any data if a key or integrity check fails.
    connection = op.get_bind()
    while True:
        rows = connection.execute(text(
            """SELECT id,actor_id,voice_audio,voice_mime,voice_sha256,voice_metadata,provider_transcript,safe_result
               FROM turns WHERE voice_audio IS NOT NULL
               AND voice_metadata->>'schema' IS DISTINCT FROM 'aes-gcm-v1' ORDER BY id LIMIT 8 FOR UPDATE"""
        )).mappings().all()
        if not rows:
            return
        for row in rows:
            owner, attempt = row["actor_id"], row["id"]
            raw = bytes(row["voice_audio"])
            if sha256(raw).hexdigest() != row["voice_sha256"]:
                raise ValueError("Original decision evidence integrity failure")
            encrypted, tag = seal(owner,attempt,"audio",raw)
            metadata = dict(row["voice_metadata"])
            interpretation = {name:metadata.pop(name) for name in (
                "normalized","decision","provider","model","confidence","finished_at","transcript_origin"
            ) if name in metadata}
            metadata.update(audio_header=tag,sha256=row["voice_sha256"],mime=row["voice_mime"],length=len(raw))
            stored = {"schema":"aes-gcm-v1", "duplicate_audio":metadata["duplicate_audio"],
                      "capture":protect(owner,attempt,"capture",metadata)}
            if row["safe_result"] is not None:
                interpretation.update(provider_transcript=row["provider_transcript"], outcome=row["safe_result"])
                stored["interpretation"] = protect(owner,attempt,"interpretation",interpretation)
            elif row["provider_transcript"] is not None:
                raise ValueError("Review incomplete legacy evidence before migration")
            connection.execute(text("""UPDATE turns SET voice_audio=:encrypted,voice_metadata=CAST(:meta AS jsonb),
                                   provider_transcript=NULL WHERE id=:id"""),
                               dict(encrypted=encrypted,meta=canonical(stored),id=attempt))


def upgrade() -> None:
    op.execute("""ALTER TABLE turns ADD COLUMN voice_held boolean NOT NULL DEFAULT false,
                ADD COLUMN voice_purged_at timestamptz""")
    seal_existing()
    op.execute("""CREATE INDEX voice_due ON turns(voice_expires_at,id)
                  WHERE voice_audio IS NOT NULL AND NOT voice_held""")
    op.execute("""
        CREATE FUNCTION guard_voice_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.modality IS DISTINCT FROM 'VOICE_DECISION' THEN
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            IF NEW.modality IS DISTINCT FROM 'VOICE_DECISION' THEN RETURN NEW; END IF;
          ELSIF TG_OP='UPDATE' THEN
            IF OLD.status='RUNNING' AND NEW.status IN ('COMPLETED','FAILED')
              AND NEW.safe_result IS NOT NULL
              AND (to_jsonb(OLD)-ARRAY['status','error_code','safe_result','voice_metadata','updated_at'])
                = (to_jsonb(NEW)-ARRAY['status','error_code','safe_result','voice_metadata','updated_at'])
              AND NEW.voice_metadata @> OLD.voice_metadata THEN RETURN NEW;
            END IF;
            IF current_setting('mandivoice.evidence_operation',true)='hold'
              AND OLD.voice_purged_at IS NULL
              AND (to_jsonb(OLD)-'voice_held'-'updated_at')=(to_jsonb(NEW)-'voice_held'-'updated_at')
              THEN RETURN NEW;
            END IF;
            IF current_setting('mandivoice.evidence_operation',true)='purge'
              AND OLD.status<>'RUNNING' AND NOT OLD.voice_held AND OLD.voice_expires_at<=clock_timestamp()
              AND OLD.voice_audio IS NOT NULL AND NEW.voice_audio IS NULL AND NEW.voice_metadata IS NULL
              AND NEW.provider_transcript IS NULL AND NEW.voice_purged_at IS NOT NULL
              AND (to_jsonb(OLD)-ARRAY['voice_audio','voice_metadata','provider_transcript','voice_purged_at','updated_at'])
                = (to_jsonb(NEW)-ARRAY['voice_audio','voice_metadata','provider_transcript','voice_purged_at','updated_at'])
              THEN RETURN NEW;
            END IF;
          END IF;
          RAISE EXCEPTION 'Immutable voice evidence' USING ERRCODE='23514';
        END $$""")
    op.execute("""CREATE TRIGGER protect_voice_evidence BEFORE UPDATE OR DELETE ON turns
                  FOR EACH ROW EXECUTE FUNCTION guard_voice_evidence()""")


def downgrade() -> None:
    if op.get_bind().execute(text("SELECT 1 FROM turns WHERE modality='VOICE_DECISION' LIMIT 1")).first():
        raise ValueError("Restore the protected backup instead of downgrading recorded evidence")
    op.execute("DROP TRIGGER protect_voice_evidence ON turns")
    op.execute("DROP FUNCTION guard_voice_evidence()")
    op.execute("DROP INDEX voice_due")
    op.execute("ALTER TABLE turns DROP COLUMN voice_held, DROP COLUMN voice_purged_at")
