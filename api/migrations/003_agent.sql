-- Agent penawaran: percakapan per pengguna dan catatan setiap panggilan model bahasa.

-- Satu percakapan milik satu pengguna. Pengguna lain di tenant yang sama tidak bisa membacanya
-- (disaring di kode), tenant lain tidak bisa sama sekali (RLS).
CREATE TABLE chat_threads (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    title text NOT NULL DEFAULT 'Percakapan baru',
    -- Pesan untuk ditampilkan: [{role, text, proposal?, quote?}].
    messages jsonb NOT NULL DEFAULT '[]',
    -- Riwayat mentah untuk model (termasuk panggilan tool), dipotong beberapa giliran terakhir.
    history jsonb NOT NULL DEFAULT '[]',
    -- Usulan terakhir dari hitung_penawaran. Tombol Konfirmasi menyimpan persis usulan ini.
    proposal jsonb,
    -- Mencegah dua pesan diproses bersamaan di percakapan yang sama.
    busy_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX chat_threads_recent ON chat_threads (tenant_id, user_id, updated_at DESC);

-- Setiap panggilan model dicatat: dasar laporan pemakaian, biaya, dan kuota per tenant (F6).
CREATE TABLE llm_calls (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    feature text NOT NULL CHECK (feature IN ('quote_agent', 'analytics')),
    model text NOT NULL,
    input_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0,
    thought_tokens integer NOT NULL DEFAULT 0,
    latency_ms integer NOT NULL DEFAULT 0,
    ok boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX llm_calls_tenant ON llm_calls (tenant_id, created_at DESC);

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['chat_threads', 'llm_calls'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
            'WITH CHECK (tenant_id = current_tenant())', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_threads TO app_rw;
-- Catatan pemakaian hanya ditambah, tidak pernah diubah atau dihapus oleh aplikasi.
GRANT SELECT, INSERT ON llm_calls TO app_rw;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
