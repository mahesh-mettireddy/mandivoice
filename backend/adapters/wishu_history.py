"""Read and clear only the current authenticated user's optional dialogue."""

from typing import Any
from uuid import UUID

from adapters.wishu_store import session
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
        f"""SELECT id,client_turn_id,created_at,status,error_code,modality,locale,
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
