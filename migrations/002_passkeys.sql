BEGIN;
CREATE TABLE IF NOT EXISTS go_auth_credentials (
  credential_id BYTEA PRIMARY KEY,
  public_key BYTEA NOT NULL,
  sign_count BIGINT NOT NULL DEFAULT 0,
  registered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_used_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS go_auth_challenges (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('register','login')),
  challenge BYTEA NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS go_auth_bootstrap (
  id INTEGER PRIMARY KEY CHECK(id=1),
  secret_hash TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ
);
COMMIT;
