"""Read and clear only the current authenticated user's optional dialogue."""

from typing import Any
from uuid import UUID

from adapters.wishu_store import lock_owner, resume, session
from intelligence.contracts import Task
from shared.core import Fault, Principal, Uow, require

_VISIBLE = """actor_id=:owner AND modality IN ('TEXT','AUDIO')
              AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()"""


def list_history(u: Uow, actor: Principal, *, query: str, cursor: UUID | None, limit: int) -> dict[str, Any]:
    session(u, actor)
    cursor_row = None
    if cursor:
        cursor_row = u.one(
            f"SELECT id,created_at FROM turns WHERE id=:id AND {_VISIBLE}",
            id=cursor,
            owner=actor.user_id,
        )
        require(cursor_row, "NOT_FOUND", 404)
    entries = u.all(
        f"""SELECT id,client_turn_id,created_at,status,error_code,modality,locale,generation,
               context_ref #> '{{snapshot,task_ref}}' AS task_ref,
               original_text,provider_transcript,corrected_text,response_text,context_ref
           FROM turns WHERE {_VISIBLE}
           AND (CAST(:cursor AS uuid) IS NULL OR (created_at,id) < (CAST(:stamp AS timestamptz),:cursor))
           AND (:q='' OR strpos(lower(concat_ws(' ',original_text,provider_transcript,corrected_text,response_text)),
                                 lower(:q))>0)
           ORDER BY created_at DESC,id DESC LIMIT :count""",
        owner=actor.user_id,
        cursor=cursor,
        stamp=cursor_row["created_at"] if cursor_row else None,
        q=query.strip(),
        count=limit + 1,
    )
    return {
        "items": entries[:limit],
        "next_cursor": entries[limit - 1]["id"] if len(entries) > limit else None,
    }


def resume_history(u: Uow, actor: Principal, turn_id: UUID) -> dict[str, Any]:
    lock_owner(u, actor)
    entry = u.one(
        f"""SELECT context_ref #> '{{snapshot,task_ref}}' AS task FROM turns
            WHERE id=:id AND {_VISIBLE} AND status='COMPLETED' FOR UPDATE""",
        owner=actor.user_id, id=turn_id,
    )
    if not entry or not entry["task"]:
        raise Fault("NOT_FOUND", 404)
    return resume(u, actor, Task.model_validate(entry["task"]))


def expire_history(u: Uow, limit: int) -> int:
    if not 1 <= limit <= 500:
        raise ValueError("Batch must contain 1 to 500 entries")
    u.run(
        """WITH due_mem AS (
               SELECT id FROM conversation_memory
                WHERE expires_at<=clock_timestamp()
                ORDER BY expires_at,id LIMIT :limit FOR UPDATE SKIP LOCKED
           )
           DELETE FROM conversation_memory m USING due_mem WHERE m.id=due_mem.id""",
        limit=limit,
    )
    return u.run("""WITH due AS (
            SELECT id FROM turns WHERE modality IN ('TEXT','AUDIO') AND history_deleted_at IS NULL
            AND history_expires_at<=clock_timestamp() ORDER BY history_expires_at,id
            LIMIT :limit FOR UPDATE SKIP LOCKED)
        UPDATE turns SET original_text=NULL,provider_transcript=NULL,corrected_text=NULL,
            response_text=NULL,context_ref=NULL,safe_result=NULL,history_deleted_at=clock_timestamp(),
            status=CASE WHEN status='RUNNING' THEN 'CANCELLED' ELSE status END
        FROM due WHERE turns.id=due.id""", limit=limit)


def clear_history(u: Uow, actor: Principal, turn_id: UUID) -> None:
    session(u, actor)
    # Cancel an active dialogue before a late result can persist. The request hash
    # survives to retain replay identity. This never clears VOICE_DECISION data.
    n = u.run(
        """UPDATE turns
           SET original_text=NULL,provider_transcript=NULL,corrected_text=NULL,response_text=NULL,
               context_ref=NULL,safe_result=NULL,history_deleted_at=clock_timestamp(),
               status=CASE WHEN status='RUNNING' THEN 'CANCELLED' ELSE status END
           WHERE actor_id=:actor AND id=:id AND modality IN ('TEXT','AUDIO')
                AND history_deleted_at IS NULL""",
        actor=actor.user_id,
        id=turn_id,
    )
    if not n:
        turn = u.one(
            "SELECT history_deleted_at FROM turns WHERE id=:id AND actor_id=:actor AND modality IN ('TEXT','AUDIO')",
            actor=actor.user_id,
            id=turn_id,
        )
        if not turn or turn["history_deleted_at"] is None:
            raise Fault("NOT_FOUND", 404)


if __name__ == "__main__":
    import argparse

    from adapters.access import Sql, engine

    parser = argparse.ArgumentParser(description="Expire optional dialogue for inactive accounts too")
    parser.add_argument("--expire", action="store_true", required=True)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    with engine.begin() as connection:
        print(expire_history(Sql(connection), args.limit))
