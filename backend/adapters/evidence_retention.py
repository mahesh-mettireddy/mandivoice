"""Private operator maintenance. No HTTP route or autonomous deletion."""

import argparse
from uuid import UUID, uuid4

from adapters.access import Sql, engine
from shared.core import Uow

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
    group.add_argument("--purge", action="store_true")
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    with engine.begin() as connection:
        u = Sql(connection)
        if args.hold or args.release:
            print("Hold changes", hold(u, args.hold or args.release, bool(args.hold)))
        elif args.purge:
            print("Purged attempts", purge(u, args.limit))
        else:
            print("Eligible attempts", connection.exec_driver_sql(f"SELECT count(*) FROM turns WHERE {DUE}").scalar())


if __name__ == "__main__":
    main()
