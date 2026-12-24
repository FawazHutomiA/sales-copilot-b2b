-- F9: kunci API untuk klien luar (server MCP). Satu kunci milik satu pengguna dan mewarisi perannya,
-- tetapi wewenangnya dipersempit di kode (auth.KEY_DENIED) dan rutenya dibatasi (main.KEY_ROUTES).
-- Seperti sessions, tabel ini hanya dibaca kode platform: app_rw tidak diberi akses.

CREATE TABLE api_keys (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
    prefix text NOT NULL,
    key_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    revoked_at timestamptz,
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX api_keys_user ON api_keys (user_id, created_at DESC);
