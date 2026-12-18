-- Penawaran harga. Setiap baris menyimpan salinan harga saat dihitung, sehingga perubahan harga
-- produk di kemudian hari tidak mengubah penawaran yang sudah dibuat.

CREATE TABLE quotes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    number text NOT NULL,
    customer_id bigint NOT NULL,
    sales_id uuid NOT NULL,
    -- draft: masih disusun. Status lain dipakai alur persetujuan dan pengiriman (F3).
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'sent', 'expired')),
    -- Hasil pemeriksaan aturan untuk seluruh penawaran: ok, approval, atau rejected.
    check_status text NOT NULL CHECK (check_status IN ('ok', 'approval', 'rejected')),
    note text NOT NULL DEFAULT '',
    valid_until date NOT NULL,
    gross_total bigint NOT NULL CHECK (gross_total >= 0),
    discount_total bigint NOT NULL CHECK (discount_total >= 0),
    total bigint NOT NULL CHECK (total >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, number),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id),
    FOREIGN KEY (tenant_id, sales_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX quotes_recent ON quotes (tenant_id, created_at DESC);

CREATE TABLE quote_lines (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    quote_id bigint NOT NULL,
    position integer NOT NULL,
    product_id bigint NOT NULL,
    qty integer NOT NULL CHECK (qty > 0),
    base_price bigint NOT NULL CHECK (base_price >= 0),
    unit_cost bigint NOT NULL CHECK (unit_cost >= 0),
    tier_name text,
    tier_discount_pct numeric(5, 2) NOT NULL DEFAULT 0,
    extra_discount_pct numeric(5, 2) NOT NULL DEFAULT 0,
    unit_price bigint NOT NULL CHECK (unit_price >= 0),
    line_total bigint NOT NULL CHECK (line_total >= 0),
    check_status text NOT NULL CHECK (check_status IN ('ok', 'approval', 'rejected')),
    check_reason text NOT NULL DEFAULT '',
    UNIQUE (tenant_id, quote_id, position),
    FOREIGN KEY (tenant_id, quote_id) REFERENCES quotes (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, product_id) REFERENCES products (tenant_id, id)
);

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['quotes', 'quote_lines'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
            'WITH CHECK (tenant_id = current_tenant())', t);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app_rw', t);
    END LOOP;
END $$;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
