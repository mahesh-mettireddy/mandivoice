"""Scoped activity and sanitized operational read models."""
from uuid import UUID

from shared.core import Principal, Uow, require


def activity(u: Uow, actor: Principal, cursor: UUID | None, limit: int):
    rows = u.all(
        """SELECT id,event_type,entity_kind,entity_id,created_at,safe_payload
        FROM activity_events WHERE recipient_id=:actor
        AND (CAST(:cursor AS uuid) IS NULL OR (created_at,id)<(
          SELECT created_at,id FROM activity_events WHERE id=:cursor AND recipient_id=:actor))
        ORDER BY created_at DESC,id DESC LIMIT :limit""",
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
          AND (CAST(:cursor AS uuid) IS NULL OR (a.committed_at,a.id)<(
            SELECT committed_at,id FROM agreements WHERE id=:cursor
            AND ((:role='SELLER' AND seller_id=:actor) OR (:role='BUYER' AND buyer_id=:actor))))
        ORDER BY a.committed_at DESC,a.id DESC LIMIT :limit""",
        actor=actor.user_id,role=actor.role,cursor=cursor,limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def timeline(u: Uow, actor: Principal, cursor: UUID | None, limit: int, category: str, query: str):
    require(actor.role in ("SELLER", "BUYER"), "FORBIDDEN", 403)
    rows = u.all(
        """WITH visible AS (
             SELECT id,created_at,'CONVERSATION' AS category,jsonb_build_object(
               'status',status,'locale',locale,'error_code',error_code,'snapshot',context_ref->'snapshot',
               'original_text',original_text,'provider_transcript',provider_transcript,
               'corrected_text',corrected_text,'response_text',response_text) AS details
             FROM turns WHERE actor_id=:actor AND modality IN ('TEXT','AUDIO')
               AND history_deleted_at IS NULL AND history_expires_at>clock_timestamp()
             UNION ALL
             SELECT id,created_at,'DECISION',jsonb_build_object(
               'status',COALESCE(safe_result->>'status',status),'provider_transcript',provider_transcript,
               'evidence_id',id,'proposal_action', (SELECT p.action_kind FROM proposals p WHERE p.id=turns.target_id AND p.actor_id=turns.actor_id))
             FROM turns WHERE actor_id=:actor AND modality='VOICE_DECISION'
               AND voice_audio IS NOT NULL AND voice_expires_at>clock_timestamp()
             UNION ALL
             SELECT p.id,CASE WHEN p.execution_outcome IS NULL THEN p.expires_at ELSE p.updated_at END,
               'DECISION',jsonb_build_object('proposal_action',p.action_kind,
                 'status',coalesce(p.execution_outcome->>'status','EXPIRED'))
             FROM proposals p WHERE p.actor_id=:actor
               AND (p.execution_outcome IS NOT NULL OR p.expires_at<=statement_timestamp())
               AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.actor_id=:actor AND t.target_id=p.id
                 AND t.modality='VOICE_DECISION' AND t.safe_result=p.execution_outcome
                 AND t.voice_audio IS NOT NULL AND t.voice_expires_at>statement_timestamp())
             UNION ALL
             SELECT id,created_at,CASE WHEN entity_kind='OFFER' THEN 'OFFER' ELSE 'DECISION' END,
               safe_payload || jsonb_build_object('event_type',event_type,'status',Coalesce(safe_payload->>'status',event_type))
             FROM activity_events WHERE recipient_id=:actor AND entity_kind<>'VOICE_EVIDENCE'
             UNION ALL
             SELECT a.id,a.committed_at,'AGREEMENT',jsonb_build_object('status','COMMITTED',
               'commodity',c.canonical_name,'qty_kg',a.qty_kg,'total_paise',a.total_paise)
             FROM agreements a JOIN commodities c ON c.id=a.commodity_id
             WHERE ((:role='SELLER' AND a.seller_id=:actor) OR (:role='BUYER' AND a.buyer_id=:actor))
           )
           SELECT id,created_at,category,details FROM visible
           WHERE (:category='ALL' OR category=:category)
             AND (:query='' OR strpos(lower(details::text),lower(:query))>0)
             AND (CAST(:cursor AS uuid) IS NULL OR (created_at,id)<(
                 SELECT created_at,id FROM visible WHERE id=:cursor))
           ORDER BY created_at DESC,id DESC LIMIT :limit""",
        actor=actor.user_id, role=actor.role, cursor=cursor, category=category, query=query.strip(), limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def stats(u: Uow, actor: Principal):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    return u.one(
        """SELECT (SELECT count(*) FROM users WHERE role='BUYER') AS buyers,
              (SELECT count(*) FROM users WHERE role='SELLER') AS sellers,
              (SELECT count(*) FROM listings WHERE status='PUBLISHED' AND available_until>clock_timestamp()) AS listings,
              (SELECT count(*) FROM agreements) AS agreements, count(*) AS requests,
              (SELECT max(observed_on) FROM market_observations) AS market_date,
              count(*) FILTER (WHERE route_kind='/api/v1/wishu/turn') AS wishu_requests,
              count(*) FILTER (WHERE status>=500) AS failures,
              100.0*count(*) FILTER (WHERE status>=500)/nullif(count(*),0) AS failure_percent,
              percentile_cont(.5) WITHIN GROUP(ORDER BY duration_ms) AS p50_ms,
              percentile_cont(.95) WITHIN GROUP(ORDER BY duration_ms) AS p95_ms
              FROM request_metrics WHERE provider IS NULL
              AND created_at>=statement_timestamp()-interval '7 days'"""
    )


def requests(u: Uow, actor: Principal, cursor: UUID | None, limit: int):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    rows = u.all(
        """SELECT id,request_id,route_kind,status,duration_ms,created_at FROM request_metrics
          WHERE provider IS NULL AND created_at>=statement_timestamp()-interval '7 days'
          AND (CAST(:cursor AS uuid) IS NULL OR (created_at,id)<(
              SELECT created_at,id FROM request_metrics WHERE id=:cursor AND provider IS NULL))
          ORDER BY created_at DESC,id DESC LIMIT :limit""",
        cursor=cursor,limit=limit+1,
    )
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}


def providers(u: Uow, actor: Principal):
    require(actor.role=="ADMIN","FORBIDDEN",403)
    return {"items":u.all("""SELECT provider,count(*) AS requests,count(*) FILTER(WHERE status>=500) AS failures,
                              sum(fallback_count) AS fallbacks, sum(tokens_in) AS tokens_in,sum(tokens_out) AS tokens_out,
                              percentile_cont(.95) WITHIN GROUP(ORDER BY duration_ms) AS p95_ms,
                              array_remove(array_agg(DISTINCT error_category),NULL) AS errors
                            FROM request_metrics WHERE provider IS NOT NULL
                            AND created_at>=statement_timestamp()-interval '7 days'
                            GROUP BY provider ORDER BY provider LIMIT 100"""),
            "next_cursor":None}


def earnings(u: Uow, actor: Principal):
    """Use one snapshot for all committed agreements and remaining active stock."""
    require(actor.role == "SELLER", "FORBIDDEN", 403)
    row = u.one(
        """SELECT * FROM (
          SELECT count(*) AS agreements, coalesce(sum(qty_kg),0) AS agreed_kg,
                 coalesce(sum(total_paise),0) AS agreed_paise
          FROM agreements WHERE seller_id=:seller
        ) sales CROSS JOIN (
          SELECT coalesce(sum(remaining_qty_kg),0) AS unsold_kg,
                 coalesce(sum(remaining_qty_kg::bigint * ask_rate_paise_per_kg),0) AS indicative_paise
          FROM listings WHERE seller_id=:seller AND status='PUBLISHED'
             AND available_until>statement_timestamp() AND remaining_qty_kg>0
        ) stock""", seller=actor.user_id,
    )
    assert row is not None
    require(all(0 <= n <= 2**53 - 1 for n in row.values()), "AMOUNT_LIMIT")
    return {key: int(n) for key, n in row.items()}
