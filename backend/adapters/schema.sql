CREATE TABLE localities (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), pin char(6) NOT NULL CHECK(pin ~ '^[1-9][0-9]{5}$'),
 office_name text NOT NULL, district text NOT NULL, state text NOT NULL,
 source_version text NOT NULL, source_ref text NOT NULL, UNIQUE(source_version,source_ref)
);
CREATE INDEX locality_pin ON localities(pin);
CREATE TABLE users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), username text UNIQUE NOT NULL,
 password_hash text NOT NULL, role text NOT NULL CHECK(role IN ('BUYER','SELLER','ADMIN')),
 enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE profiles (
 user_id uuid PRIMARY KEY REFERENCES users, display_name text NOT NULL,
 language text NOT NULL CHECK(language IN ('en','hi','te')), locality_id uuid NOT NULL REFERENCES localities,
 preferences jsonb NOT NULL DEFAULT '{}', version integer NOT NULL DEFAULT 1 CHECK(version>0)
);
CREATE TABLE sessions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES users,
 token_hash text UNIQUE NOT NULL,csrf_hash text NOT NULL,expires_at timestamptz NOT NULL, revoked_at timestamptz
);
CREATE INDEX session_actor ON sessions(user_id,expires_at);
CREATE TABLE auth_attempts (bucket text PRIMARY KEY, attempts integer NOT NULL, started_at timestamptz NOT NULL);
CREATE TABLE request_metrics (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),request_id uuid NOT NULL UNIQUE,route_kind text NOT NULL,
 provider text,model text,status integer NOT NULL,duration_ms integer NOT NULL CHECK(duration_ms>=0),
 error_category text,tokens_in integer,tokens_out integer,fallback_count integer NOT NULL DEFAULT 0
);
