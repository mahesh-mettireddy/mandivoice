CREATE TABLE offers(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),buyer_id uuid NOT NULL REFERENCES users,seller_id uuid NOT NULL REFERENCES users,
 listing_id uuid NOT NULL REFERENCES listings,goal_id uuid REFERENCES buyer_goals,current_terms_version integer NOT NULL DEFAULT 1 CHECK(current_terms_version>0),
 state text NOT NULL DEFAULT 'OPEN' CHECK(state IN ('OPEN','COMMITTED','REJECTED','WITHDRAWN','CANCELLED','EXPIRED')),
 version integer NOT NULL DEFAULT 1 CHECK(version>0),CHECK(buyer_id<>seller_id)
);
CREATE INDEX offer_listing ON offers(listing_id,state);
CREATE INDEX offer_goal ON offers(goal_id,state);
CREATE INDEX offer_buyer ON offers(buyer_id,state);
CREATE INDEX offer_seller ON offers(seller_id,state);
CREATE TABLE offer_terms(
 offer_id uuid REFERENCES offers,terms_version integer CHECK(terms_version>0),PRIMARY KEY(offer_id,terms_version),
 qty_kg positive_quantity NOT NULL,rate_paise_per_kg positive_rate NOT NULL,total_paise money_value NOT NULL CHECK(total_paise=qty_kg*rate_paise_per_kg),
 collection_terms jsonb NOT NULL,expires_at timestamptz NOT NULL,goal_revision integer CHECK(goal_revision>0),
 reviewed_remaining_qty bigint CHECK(reviewed_remaining_qty BETWEEN 0 AND 1000000),
 reviewed_remaining_budget_mode text CHECK(reviewed_remaining_budget_mode IN ('CAPPED','UNLIMITED')),
 reviewed_remaining_budget_paise money_value,
 proposer_id uuid NOT NULL REFERENCES users,terms_hash text NOT NULL
);
ALTER TABLE offers ADD CONSTRAINT current_terms FOREIGN KEY(id,current_terms_version) REFERENCES offer_terms DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE proposals(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),actor_id uuid NOT NULL REFERENCES users,action_kind text NOT NULL,target_kind text NOT NULL,
 target_id uuid,listing_id uuid REFERENCES listings,offer_id uuid REFERENCES offers,goal_id uuid REFERENCES buyer_goals,
 expected_versions jsonb NOT NULL,canonical_payload jsonb NOT NULL,payload_hash text NOT NULL,consequence_summary_key text NOT NULL,
 state text NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','EXECUTED','REJECTED','STALE','EXPIRED')),
 expires_at timestamptz NOT NULL,execution_outcome jsonb
);
CREATE INDEX proposal_listing ON proposals(listing_id,state);
CREATE INDEX proposal_offer ON proposals(offer_id,state);
CREATE INDEX proposal_actor ON proposals(actor_id,state);
CREATE TABLE partial_consents(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),buyer_id uuid NOT NULL REFERENCES users,goal_id uuid NOT NULL REFERENCES buyer_goals,
 goal_revision integer NOT NULL CHECK(goal_revision>0),listing_id uuid NOT NULL REFERENCES listings,qty_kg positive_quantity NOT NULL,
 reviewed_remaining_qty positive_quantity NOT NULL CHECK(reviewed_remaining_qty>qty_kg),
 reviewed_budget_mode text NOT NULL CHECK(reviewed_budget_mode IN ('CAPPED','UNLIMITED')),reviewed_remaining_budget money_value,
 CHECK((reviewed_budget_mode='CAPPED')=(reviewed_remaining_budget IS NOT NULL)),
 max_rate_paise_per_kg positive_rate NOT NULL,pickup_scope_hash text NOT NULL,expires_at timestamptz NOT NULL,
 source_proposal_id uuid UNIQUE NOT NULL REFERENCES proposals,state text NOT NULL DEFAULT 'VALID' CHECK(state IN ('VALID','INVALIDATED')),
 bound_offer_id uuid,bound_terms_version integer,CHECK((bound_offer_id IS NULL)=(bound_terms_version IS NULL)),
 FOREIGN KEY(bound_offer_id,bound_terms_version) REFERENCES offer_terms
);
CREATE UNIQUE INDEX consent_once ON partial_consents(bound_offer_id,bound_terms_version) WHERE state='VALID' AND bound_offer_id IS NOT NULL;
CREATE INDEX consent_listing ON partial_consents(listing_id,state);
CREATE INDEX consent_goal ON partial_consents(goal_id);
CREATE TABLE offer_approvals(
 offer_id uuid, terms_version integer,actor_id uuid REFERENCES users,approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 approval_proposal_id uuid UNIQUE NOT NULL REFERENCES proposals,PRIMARY KEY(offer_id,terms_version,actor_id),
 FOREIGN KEY(offer_id,terms_version) REFERENCES offer_terms
);
CREATE TABLE agreements(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),offer_id uuid UNIQUE NOT NULL REFERENCES offers,terms_version integer NOT NULL,
 buyer_id uuid NOT NULL REFERENCES users,seller_id uuid NOT NULL REFERENCES users,listing_id uuid NOT NULL REFERENCES listings,
 goal_id uuid REFERENCES buyer_goals,commodity_id uuid NOT NULL REFERENCES commodities,qty_kg positive_quantity NOT NULL,
 rate_paise_per_kg positive_rate NOT NULL,total_paise money_value NOT NULL CHECK(total_paise=qty_kg*rate_paise_per_kg),
 agreed_terms jsonb NOT NULL,terms_hash text NOT NULL,committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(offer_id,terms_version) REFERENCES offer_terms, CHECK(buyer_id<>seller_id)
);
CREATE INDEX ledger_goal ON agreements(goal_id);
CREATE INDEX ledger_buyer ON agreements(buyer_id);
CREATE INDEX ledger_seller ON agreements(seller_id);
CREATE INDEX ledger_listing ON agreements(listing_id);
CREATE TABLE idempotency(
 actor_id uuid REFERENCES users,key text,action_kind text NOT NULL,request_hash text NOT NULL,result_code text,outcome jsonb,
 PRIMARY KEY(actor_id,key)
);
CREATE TABLE activity_events(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), event_type text NOT NULL,actor_id uuid REFERENCES users, entity_kind text NOT NULL,
 entity_id uuid NOT NULL,recipient_id uuid NOT NULL REFERENCES users,safe_payload jsonb NOT NULL,dedup_key text NOT NULL UNIQUE
);
CREATE INDEX recipient_events ON activity_events(recipient_id,created_at DESC);
CREATE FUNCTION deny_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Immutable commercial record' USING ERRCODE='23514'; END; $$;
CREATE FUNCTION immutable_fields() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (to_jsonb(NEW) - TG_ARGV) IS DISTINCT FROM (to_jsonb(OLD) - TG_ARGV) THEN
  RAISE EXCEPTION 'Immutable fields' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER proposal_payload BEFORE UPDATE ON proposals FOR EACH ROW EXECUTE FUNCTION immutable_fields('state','execution_outcome','updated_at');
CREATE TRIGGER offer_identity BEFORE UPDATE ON offers FOR EACH ROW EXECUTE FUNCTION immutable_fields('state','current_terms_version','version','updated_at');
CREATE TRIGGER listing_identity BEFORE UPDATE ON listings FOR EACH ROW EXECUTE FUNCTION immutable_fields('status','available_until','confirmed_at','remaining_qty_kg','version','updated_at');
CREATE TRIGGER terminal_proposal BEFORE UPDATE ON proposals FOR EACH ROW WHEN (OLD.execution_outcome IS NOT NULL) EXECUTE FUNCTION deny_rewrite();
CREATE TRIGGER terminal_outcome BEFORE UPDATE ON idempotency FOR EACH ROW WHEN (OLD.outcome IS NOT NULL) EXECUTE FUNCTION deny_rewrite();
