CREATE DOMAIN positive_quantity AS bigint CHECK(VALUE BETWEEN 1 AND 1000000);
CREATE DOMAIN positive_rate AS bigint CHECK(VALUE BETWEEN 1 AND 1000000);
CREATE DOMAIN money_value AS bigint CHECK(VALUE BETWEEN 0 AND 1000000000000);
CREATE TABLE commodities(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), canonical_name text NOT NULL UNIQUE, kind text NOT NULL,enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE commodity_aliases(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), commodity_id uuid NOT NULL REFERENCES commodities,
 locale text NOT NULL,normalized_alias text NOT NULL, UNIQUE(locale,normalized_alias,commodity_id)
);
CREATE TABLE varieties(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),commodity_id uuid NOT NULL REFERENCES commodities,
 name text NOT NULL, UNIQUE(commodity_id,name), UNIQUE(commodity_id,id)
);
CREATE TABLE market_observations(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),source text NOT NULL,source_record_key text NOT NULL,
 market text NOT NULL,state text NOT NULL,district text NOT NULL,commodity_id uuid NOT NULL REFERENCES commodities,
 variety_id uuid, grade text,observed_on date NOT NULL,retrieved_at timestamptz NOT NULL,original_unit text NOT NULL,
 raw_min numeric,raw_modal numeric,raw_max numeric,min_paise_per_kg bigint,modal_paise_per_kg bigint,max_paise_per_kg bigint,
 source_uri text NOT NULL,quality_flag text NOT NULL,
 CHECK(raw_min>0 AND raw_modal>0 AND raw_max>0 AND raw_min<=raw_modal AND raw_modal<=raw_max AND raw_min<=raw_max),
 CHECK(min_paise_per_kg>0 AND modal_paise_per_kg>0 AND max_paise_per_kg>0 AND min_paise_per_kg<=modal_paise_per_kg AND modal_paise_per_kg<=max_paise_per_kg AND min_paise_per_kg<=max_paise_per_kg),
 UNIQUE(source,source_record_key), FOREIGN KEY(commodity_id,variety_id) REFERENCES varieties(commodity_id,id)
);
CREATE INDEX market_date ON market_observations(commodity_id,variety_id,state,district,observed_on DESC);
CREATE TABLE listings(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),seller_id uuid NOT NULL REFERENCES users,
 commodity_id uuid NOT NULL REFERENCES commodities,variety_id uuid,declared_grade text,locality_id uuid NOT NULL REFERENCES localities,
 pickup_mode text NOT NULL,ready_on date NOT NULL,available_until timestamptz NOT NULL,confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 initial_qty_kg positive_quantity NOT NULL,remaining_qty_kg bigint NOT NULL CHECK(remaining_qty_kg BETWEEN 0 AND initial_qty_kg),
 ask_rate_paise_per_kg positive_rate NOT NULL,divisible boolean NOT NULL,
 status text NOT NULL DEFAULT 'PUBLISHED' CHECK(status IN ('PUBLISHED','SOLD_OUT','CLOSED','EXPIRED')),
 version integer NOT NULL DEFAULT 1 CHECK(version>0),replaces_listing_id uuid UNIQUE REFERENCES listings,
 CHECK(available_until>confirmed_at AND available_until>ready_on::timestamp AT TIME ZONE 'Asia/Kolkata'),
 CHECK(status!='PUBLISHED' OR remaining_qty_kg>0),
 FOREIGN KEY(commodity_id,variety_id) REFERENCES varieties(commodity_id,id)
);
CREATE INDEX market_list ON listings(status,commodity_id,locality_id,ask_rate_paise_per_kg);
CREATE INDEX seller_list ON listings(seller_id,status);
CREATE TABLE produce_drafts(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),seller_id uuid NOT NULL REFERENCES users,
 version integer NOT NULL DEFAULT 1 CHECK(version>0),fields jsonb NOT NULL DEFAULT '{}',
 state text NOT NULL DEFAULT 'DRAFT' CHECK(state IN ('DRAFT','PUBLISHED','DISCARDED')),
 published_listing_id uuid UNIQUE REFERENCES listings
);
CREATE INDEX drafts_owner ON produce_drafts(seller_id,state);
CREATE TABLE buyer_goals(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),buyer_id uuid NOT NULL REFERENCES users,
 commodity_id uuid REFERENCES commodities,variety_id uuid,qty_kg positive_quantity,
 budget_mode text NOT NULL DEFAULT 'UNKNOWN' CHECK(budget_mode IN ('UNKNOWN','CAPPED','UNLIMITED')),
 budget_paise money_value,locality_scope jsonb NOT NULL DEFAULT '{}',needed_by date,pickup_mode text,
 grade_policy jsonb NOT NULL DEFAULT '{}',allow_multiple boolean,
 supplier_mode text NOT NULL DEFAULT 'ANY' CHECK(supplier_mode IN ('ANY','ONLY','EXCLUDE')),
 revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ACTIVE','CLOSED')),
 cloned_from_id uuid REFERENCES buyer_goals,
 CHECK((budget_mode='CAPPED')=(budget_paise IS NOT NULL)),
 CHECK(status!='ACTIVE' OR (commodity_id IS NOT NULL AND qty_kg IS NOT NULL AND needed_by IS NOT NULL AND pickup_mode IS NOT NULL
 AND allow_multiple IS NOT NULL AND budget_mode!='UNKNOWN' AND coalesce(locality_scope->>'mode','') IN ('ANY','ONLY')
 AND coalesce(grade_policy->>'mode','') IN ('ANY','EXACT'))),
 CHECK(variety_id IS NULL OR commodity_id IS NOT NULL),
 FOREIGN KEY(commodity_id,variety_id) REFERENCES varieties(commodity_id,id)
);
CREATE INDEX goal_owner ON buyer_goals(buyer_id,status);
CREATE TABLE goal_suppliers(goal_id uuid REFERENCES buyer_goals,seller_id uuid REFERENCES users,PRIMARY KEY(goal_id,seller_id));
CREATE TABLE demands(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),buyer_id uuid NOT NULL REFERENCES users,commodity_id uuid NOT NULL REFERENCES commodities,
 variety_id uuid,qty_kg positive_quantity NOT NULL,locality_scope jsonb NOT NULL,needed_by date NOT NULL,
 pickup_mode text NOT NULL, expires_at timestamptz NOT NULL,status text NOT NULL DEFAULT 'PUBLISHED' CHECK(status IN ('PUBLISHED','CLOSED','EXPIRED')),
 version integer NOT NULL DEFAULT 1 CHECK(version>0), FOREIGN KEY(commodity_id,variety_id) REFERENCES varieties(commodity_id,id)
);
CREATE INDEX demand_owner ON demands(buyer_id,status);
CREATE INDEX demand_search ON demands(commodity_id,status);
CREATE TABLE quote_batches(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),buyer_id uuid NOT NULL REFERENCES users,version integer NOT NULL DEFAULT 1 CHECK(version>0),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','CONFIRMED','DISCARDED')),commodity_id uuid REFERENCES commodities,context jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX quote_owner ON quote_batches(buyer_id);
CREATE TABLE quote_rows(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),batch_id uuid NOT NULL REFERENCES quote_batches,supplier_label text NOT NULL,
 commodity_id uuid REFERENCES commodities,variety_id uuid,qty_kg positive_quantity,rate_paise_per_kg positive_rate,divisible boolean,
 declared_attributes jsonb NOT NULL DEFAULT '{}',confirmed boolean NOT NULL DEFAULT false,
 CHECK(NOT confirmed OR (commodity_id IS NOT NULL AND qty_kg IS NOT NULL AND rate_paise_per_kg IS NOT NULL AND divisible IS NOT NULL)),
 FOREIGN KEY(commodity_id,variety_id) REFERENCES varieties(commodity_id,id)
);
CREATE INDEX row_batch ON quote_rows(batch_id);
CREATE TABLE conversations(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),user_id uuid UNIQUE NOT NULL REFERENCES users,active_task_kind text,active_task_id uuid,
 generation bigint NOT NULL DEFAULT 0,active_turn_id uuid,version integer NOT NULL DEFAULT 1 CHECK(version>0)
);
CREATE TABLE turns(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),conversation_id uuid NOT NULL REFERENCES conversations,actor_id uuid NOT NULL REFERENCES users,
 client_turn_id uuid NOT NULL,generation bigint NOT NULL,request_hash text NOT NULL,target_kind text,target_id uuid,expected_revision integer,
 status text NOT NULL CHECK(status IN ('RUNNING','COMPLETED','CANCELLED','FAILED')),safe_result jsonb,expires_at timestamptz NOT NULL,
 prompt_version text NOT NULL,provider_model text,error_code text,UNIQUE(actor_id,client_turn_id)
);
CREATE INDEX turn_expiry ON turns(expires_at);
