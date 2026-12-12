"""Private operator maintenance. No HTTP route or autonomous deletion."""

import argparse
from uuid import UUID, uuid4

from adapters.access import Sql, engine
from shared.core import Uow, canonical

DUE = """modality='VOICE_DECISION' AND status<>'RUNNING' AND voice_audio IS NOT NULL
         AND NOT voice_held AND voice_expires_at<=clock_timestamp()"""


def _audit(u: Uow, attempt: UUID, action: str) -> None:
    u.run("""INSERT INTO activity_events(event_type,entity_kind,entity_id,recipient_id,safe_payload,dedup_key)
             SELECT :action,'VOICE_EVIDENCE',id,actor_id,'{}'::jsonb,:key FROM turns WHERE id=:id""",
          action=action, id=attempt, key=str(uuid4()))


def hold(u: Uow, attempt: UUID, enabled: bool) -> int:
    u.run("SET LOCAL mandivoice.evidence_operation='hold'")
    count = u.run("""UPDATE turns SET voice_held=:flag WHERE id=:id AND modality='VOICE_DECISION'
                     AND voice_audio IS NOT NULL AND voice_held<>:flag""", id=attempt, flag=enabled)
    if count:
        _audit(u, attempt, "VOICE_HOLD" if enabled else "VOICE_RELEASE")
    return count


def interrupt(u: Uow, proposal: UUID, attempt: UUID) -> int:
    """Caller holds the proposal lock and has checked the capture lease."""
    changed = u.run("""UPDATE turns SET status='FAILED',error_code='VOICE_INTERRUPTED',
                  safe_result=CAST(:result AS jsonb),voice_metadata=voice_metadata || CAST(:meta AS jsonb)
                WHERE id=:attempt AND target_id=:proposal AND modality='VOICE_DECISION' AND status='RUNNING'""",
                attempt=attempt, proposal=proposal, result=canonical({"status":"VOICE_INTERRUPTED"}),
                meta=canonical({"finished_at":u.now(),"decision":None,"reason":"VOICE_INTERRUPTED"}))
    if changed:
        u.run("""UPDATE proposals SET voice_review=NULL WHERE id=:proposal AND state='PENDING'
                 AND execution_outcome IS NULL AND voice_review->>'attempt'=:attempt""",
              proposal=proposal, attempt=str(attempt))
        _audit(u, attempt, "VOICE_INTERRUPTED")
    return changed


def recover(u: Uow, limit: int) -> int:
    """Resolve abandoned leases even if the account never reconnects."""
    if not 1 <= limit <= 100:
        raise ValueError("Batch must contain 1 to 100 attempts")
    rows = u.all("""SELECT p.id AS proposal,t.id AS attempt FROM turns t
                JOIN proposals p ON p.id=t.target_id AND p.actor_id=t.actor_id
                WHERE t.modality='VOICE_DECISION' AND t.status='RUNNING'
                  AND t.expires_at<=statement_timestamp()
                ORDER BY t.expires_at,t.id LIMIT :limit FOR NO KEY UPDATE OF p SKIP LOCKED""",limit=limit)
    return sum(interrupt(u,row["proposal"],row["attempt"]) for row in rows)


def purge(u: Uow, limit: int) -> int:
    if not 1 <= limit <= 100:
        raise ValueError("Batch must contain 1 to 100 attempts")
    u.run("SET LOCAL mandivoice.evidence_operation='purge'")
    rows = u.all(f"""WITH expired AS (
                    SELECT id FROM turns WHERE {DUE}
                    ORDER BY voice_expires_at,id LIMIT :limit FOR UPDATE SKIP LOCKED
                  )
                  UPDATE turns SET voice_audio=NULL,voice_metadata=NULL,provider_transcript=NULL,
                       voice_purged_at=clock_timestamp()
                  WHERE id IN (SELECT id FROM expired) RETURNING id""", limit=limit)
    for row in rows:
        _audit(u, row["id"], "VOICE_PURGED")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--hold", type=UUID)
    group.add_argument("--release", type=UUID)
    group.add_argument("--recover", action="store_true")
    group.add_argument("--purge", action="store_true")
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    with engine.begin() as connection:
        u = Sql(connection)
        if args.hold or args.release:
            print("Hold changes", hold(u, args.hold or args.release, bool(args.hold)))
        elif args.recover:
            print("Expired leases recovered", recover(u, args.limit))
        elif args.purge:
            print("Purged attempts", purge(u, args.limit))
        else:
            print("Eligible attempts", connection.exec_driver_sql(f"SELECT count(*) FROM turns WHERE {DUE}").scalar())


if __name__ == "__main__":
    main()
