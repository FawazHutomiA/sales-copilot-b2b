-- Pemakaian LLM, biaya, dan kuota per paket.

-- Satu baris per pesan pengguna ke agent. Terpisah dari chat_threads supaya menghapus percakapan
-- tidak mengembalikan kuota. Pesan yang gagal dijawab (status failed) tidak dihitung.
CREATE TABLE agent_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    feature text NOT NULL CHECK (feature IN ('quote_agent', 'analytics')),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ok', 'failed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX agent_messages_tenant ON agent_messages (tenant_id, created_at DESC);

ALTER TABLE agent_messages ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_messages USING (tenant_id = current_tenant())
    WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT ON agent_messages TO app_rw;
GRANT UPDATE (status) ON agent_messages TO app_rw;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;

-- Biaya dihitung saat panggilan dicatat, jadi perubahan harga model tidak mengubah catatan lama.
ALTER TABLE llm_calls
    ADD COLUMN cost_usd numeric(12, 8) NOT NULL DEFAULT 0,
    ADD COLUMN message_id bigint,
    ADD FOREIGN KEY (tenant_id, message_id) REFERENCES agent_messages (tenant_id, id);
