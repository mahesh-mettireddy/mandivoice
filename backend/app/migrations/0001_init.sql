CREATE TABLE users(
  id TEXT PRIMARY KEY, handle TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
  preferred_lang TEXT NOT NULL DEFAULT 'en', state TEXT, district TEXT, contact_phone TEXT, created_at TEXT NOT NULL);
CREATE TABLE sessions(
  token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), csrf_token TEXT NOT NULL,
  created_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE listings(
  id TEXT PRIMARY KEY, seller_id TEXT NOT NULL REFERENCES users(id), commodity TEXT NOT NULL, variety TEXT,
  quantity_total_g INTEGER NOT NULL CHECK(quantity_total_g > 0), quantity_available_g INTEGER NOT NULL,
  ask_price_paise_per_kg INTEGER CHECK(ask_price_paise_per_kg IS NULL OR ask_price_paise_per_kg > 0),
  state TEXT, district TEXT, status TEXT NOT NULL, note TEXT, available_until TEXT,
  created_at TEXT NOT NULL, published_at TEXT,
  CHECK(quantity_available_g BETWEEN 0 AND quantity_total_g));
CREATE TABLE requirements(
  id TEXT PRIMARY KEY, buyer_id TEXT NOT NULL REFERENCES users(id), commodity TEXT NOT NULL, variety TEXT,
  quantity_required_g INTEGER NOT NULL CHECK(quantity_required_g > 0), max_price_paise_per_kg INTEGER,
  state TEXT, district TEXT, status TEXT NOT NULL, needed_by TEXT, created_at TEXT NOT NULL, published_at TEXT);
CREATE TABLE offers(
  id TEXT PRIMARY KEY, listing_id TEXT NOT NULL REFERENCES listings(id),
  from_user_id TEXT NOT NULL REFERENCES users(id), to_user_id TEXT NOT NULL REFERENCES users(id),
  quantity_g INTEGER NOT NULL CHECK(quantity_g > 0), price_paise_per_kg INTEGER NOT NULL CHECK(price_paise_per_kg > 0),
  status TEXT NOT NULL, parent_offer_id TEXT REFERENCES offers(id), version INTEGER NOT NULL DEFAULT 1,
  expires_at TEXT, created_at TEXT NOT NULL, CHECK(from_user_id <> to_user_id));
CREATE TABLE trades(
  id TEXT PRIMARY KEY, listing_id TEXT NOT NULL REFERENCES listings(id), offer_id TEXT NOT NULL REFERENCES offers(id),
  seller_id TEXT NOT NULL REFERENCES users(id), buyer_id TEXT NOT NULL REFERENCES users(id),
  terms_json TEXT NOT NULL, terms_hash TEXT NOT NULL, status TEXT NOT NULL, cancel_reason TEXT,
  created_at TEXT NOT NULL, expires_at TEXT NOT NULL, committed_at TEXT, CHECK(seller_id <> buyer_id));
CREATE UNIQUE INDEX one_pending_trade ON trades(offer_id) WHERE status = 'PENDING';
CREATE TABLE trade_approvals(
  id TEXT PRIMARY KEY, trade_id TEXT NOT NULL REFERENCES trades(id), user_id TEXT NOT NULL REFERENCES users(id),
  terms_hash TEXT NOT NULL, share_contact INTEGER NOT NULL DEFAULT 0, shared_phone TEXT, decided_at TEXT NOT NULL,
  UNIQUE(trade_id, user_id));
CREATE TABLE receipt_counter(id INTEGER PRIMARY KEY CHECK(id = 1), next_no INTEGER NOT NULL);
INSERT INTO receipt_counter(id, next_no) VALUES(1, 1);
CREATE TABLE receipts(
  id TEXT PRIMARY KEY, trade_id TEXT UNIQUE NOT NULL REFERENCES trades(id), receipt_no INTEGER UNIQUE NOT NULL,
  terms_json TEXT NOT NULL, terms_hash TEXT NOT NULL, seller_snapshot TEXT NOT NULL, buyer_snapshot TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE inventory_ledger(
  id TEXT PRIMARY KEY, listing_id TEXT NOT NULL REFERENCES listings(id), trade_id TEXT REFERENCES trades(id),
  delta_g INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE pending_actions(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), kind TEXT NOT NULL, tool_name TEXT NOT NULL,
  args_json TEXT NOT NULL, args_hash TEXT NOT NULL, status TEXT NOT NULL, expires_at TEXT NOT NULL, turn_id TEXT,
  ref_type TEXT, ref_id TEXT, result_json TEXT, decided_at TEXT, created_at TEXT NOT NULL);
CREATE INDEX pending_by_ref ON pending_actions(ref_type, ref_id, status);
CREATE TABLE conversations(
  id TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id), visitor_id TEXT, language TEXT NOT NULL,
  state_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, expires_at TEXT);
CREATE TABLE messages(
  id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id), role TEXT NOT NULL, text TEXT,
  speech_text TEXT, lang TEXT, template_id TEXT, params_json TEXT, cards_json TEXT, turn_id TEXT, created_at TEXT NOT NULL);
CREATE TABLE tool_executions(
  id TEXT PRIMARY KEY, conversation_id TEXT, turn_id TEXT, tool TEXT NOT NULL, args_json TEXT,
  authz_decision TEXT NOT NULL, status TEXT NOT NULL, error_code TEXT, duration_ms INTEGER, created_at TEXT NOT NULL);
CREATE TABLE audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor_user_id TEXT, action TEXT NOT NULL,
  entity_type TEXT, entity_id TEXT, details_json TEXT);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TABLE idempotency_keys(
  user_id TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL, response_json TEXT NOT NULL,
  created_at TEXT NOT NULL, PRIMARY KEY(user_id, key));
CREATE TABLE market_fetches(
  id TEXT PRIMARY KEY, provider TEXT NOT NULL, query_json TEXT, http_status INTEGER, status TEXT NOT NULL,
  retrieved_at TEXT NOT NULL, record_count INTEGER NOT NULL DEFAULT 0);
CREATE TABLE market_observations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, fetch_id TEXT, origin TEXT NOT NULL, commodity TEXT NOT NULL,
  variety TEXT NOT NULL DEFAULT '', grade TEXT NOT NULL DEFAULT '', state TEXT NOT NULL, district TEXT NOT NULL DEFAULT '',
  market TEXT NOT NULL, obs_date TEXT NOT NULL, min_paise_per_quintal INTEGER, max_paise_per_quintal INTEGER,
  modal_paise_per_quintal INTEGER, source_version TEXT, retrieved_at TEXT NOT NULL,
  UNIQUE(origin, commodity, variety, grade, market, obs_date));
CREATE INDEX obs_lookup ON market_observations(commodity, state, district, obs_date);
CREATE TABLE commodity_names(name TEXT PRIMARY KEY);
CREATE TABLE district_names(state TEXT NOT NULL, district TEXT NOT NULL, PRIMARY KEY(state, district));
CREATE TABLE turn_metrics(turn_id TEXT PRIMARY KEY, asr_ms INTEGER, llm_ms INTEGER, tools_ms INTEGER, created_at TEXT NOT NULL);
