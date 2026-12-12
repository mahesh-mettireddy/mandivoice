"""Scoped activity and sanitized operational read models."""
from uuid import UUID

from shared.core import Principal, Uow, require


def activity(u: Uow, actor: Principal, cursor: UUID | None, limit: int):
    rows = u.all(
        """SELECT id,event_type,entity_kind,entity_id,created_at,safe_payload
        FROM activity_events WHERE recipient_id=:actor
        AND (CAST(:cursor AS uuid) IS NULL OR id<:cursor)
        ORDER BY id DESC LIMIT :limit""",
        actor=actor.user_id,cursor=cursor,limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def history(u: Uow, actor: Principal, cursor: UUID | None, limit: int):
    require(actor.role in ("SELLER","BUYER"),"FORBIDDEN",403)
    rows = u.all(
        """SELECT a.id,a.offer_id,c.canonical_name AS commodity,a.qty_kg,a.rate_paise_per_kg,
                  a.total_paise,a.committed_at
        FROM agreements a JOIN commodities c ON c.id=a.commodity_id
        WHERE ((:role='SELLER' AND a.seller_id=:actor) OR (:role='BUYER' AND a.buyer_id=:actor))
          AND (CAST(:cursor AS uuid) IS NULL OR a.id<:cursor)
        ORDER BY a.id DESC LIMIT :limit""",
        actor=actor.user_id,role=actor.role,cursor=cursor,limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def stats(u: Uow, actor: Principal):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    return u.one(
        """SELECT (SELECT count(*) FROM users WHERE role='BUYER') AS buyers,
              (SELECT count(*) FROM users WHERE role='SELLER') AS sellers,
              (SELECT count(*) FROM listings WHERE status='PUBLISHED' AND available_until>clock_timestamp()) AS listings,
              (SELECT count(*) FROM agreements) AS agreements, count(*) AS requests,
              count(*) FILTER (WHERE status>=500) AS failures,
              percentile_cont(.5) WITHIN GROUP(ORDER BY duration_ms) AS p50_ms,
              percentile_cont(.95) WITHIN GROUP(ORDER BY duration_ms) AS p95_ms
              FROM request_metrics"""
    )


def requests(u: Uow, actor: Principal, cursor: UUID | None, limit: int):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    rows = u.all(
        """SELECT id,route_kind,status,duration_ms,created_at FROM request_metrics
          WHERE (CAST(:cursor AS uuid) IS NULL OR id<:cursor) ORDER BY id DESC LIMIT :limit""",
        cursor=cursor,limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def providers(u: Uow, actor: Principal):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    return {"items":u.all("""SELECT provider,count(*) AS requests,count(*) FILTER(WHERE status>=500) AS failures
                            FROM request_metrics WHERE provider IS NOT NULL GROUP BY provider ORDER BY provider LIMIT 100"""),
            "next_cursor":None}
