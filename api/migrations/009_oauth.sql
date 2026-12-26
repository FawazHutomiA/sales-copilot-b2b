-- Server MCP online: login OAuth 2.1 (PKCE, klien publik) untuk Claude dan klien MCP lain.
-- Klien tidak disimpan: client_id berisi nama dan redirect URI-nya sendiri (lihat oauth.py).
-- Seperti sessions dan api_keys, tabel ini hanya dibaca kode platform: app_rw tidak diberi akses.

-- Satu koneksi = satu pengguna mengizinkan satu klien. Mencabutnya mematikan semua tokennya.
CREATE TABLE oauth_grants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    client_id text NOT NULL,
    client_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    revoked_at timestamptz,
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX oauth_grants_user ON oauth_grants (user_id, created_at DESC);

-- Kode sekali pakai dari halaman izin. grant_id terisi saat ditukar.
CREATE TABLE oauth_codes (
    code_hash text PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    client_id text NOT NULL,
    redirect_uri text NOT NULL,
    code_challenge text NOT NULL,
    expires_at timestamptz NOT NULL,
    grant_id uuid REFERENCES oauth_grants (id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX oauth_codes_expiry ON oauth_codes (expires_at);

CREATE TABLE oauth_tokens (
    token_hash text PRIMARY KEY,
    grant_id uuid NOT NULL REFERENCES oauth_grants (id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('access', 'refresh')),
    expires_at timestamptz NOT NULL,
    used_at timestamptz  -- refresh token yang sudah dirotasi
);
CREATE INDEX oauth_tokens_grant ON oauth_tokens (grant_id);
CREATE INDEX oauth_tokens_expiry ON oauth_tokens (expires_at);
