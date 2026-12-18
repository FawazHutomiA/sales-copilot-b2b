-- Skema awal Tom Niaga: tenant, akun, data penjualan, RLS, dan view analitik.
--
-- Model keamanan:
--   * Pemilik tabel (role yang menjalankan migrasi) hanya dipakai oleh kode platform yang sudah
--     ditinjau: migrasi, seed, login, sesi, dan undangan.
--   * Semua permintaan pengguna berjalan dengan SET LOCAL ROLE app_rw dan app.tenant_id dari sesi
--     server. app_rw bukan pemilik tabel, jadi Row-Level Security selalu berlaku.
--   * Analitik (text-to-SQL) berjalan dengan role app_analytics yang hanya bisa SELECT pada view di
--     skema analytics. View menyaring tenant sendiri, dan role ini tidak punya akses ke tabel.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
        CREATE ROLE app_rw NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_analytics') THEN
        CREATE ROLE app_analytics NOLOGIN;
    END IF;
END $$;

-- Role yang menjalankan migrasi harus boleh SET ROLE ke dua role di atas (PostgreSQL 16+ tidak
-- memberikannya otomatis kepada pembuat role).
GRANT app_rw TO CURRENT_USER;
GRANT app_analytics TO CURRENT_USER;

-- Tenant yang sedang aktif di transaksi ini; NULL jika belum diset sehingga semua baris tersaring.
CREATE FUNCTION current_tenant() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid
$$;

-- ---------------------------------------------------------------- platform

CREATE TABLE tenants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (length(name) BETWEEN 2 AND 80),
    industry text NOT NULL DEFAULT 'umum',
    plan text NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'pro')),
    is_demo boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    email text NOT NULL UNIQUE,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('owner', 'manager', 'sales')),
    region_id bigint,
    disabled boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id)
);

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_user ON sessions (user_id);

CREATE TABLE invites (
    token_hash text PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('manager', 'sales')),
    created_by uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    used_by uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth_events (
    kind text NOT NULL,
    key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_events_lookup ON auth_events (kind, key, created_at);

-- ---------------------------------------------------------------- konfigurasi tenant

CREATE TABLE tenant_settings (
    tenant_id uuid PRIMARY KEY REFERENCES tenants (id) ON DELETE CASCADE,
    sales_discount_max numeric(5, 2) NOT NULL DEFAULT 5,
    manager_discount_max numeric(5, 2) NOT NULL DEFAULT 12,
    min_margin_pct numeric(5, 2) NOT NULL DEFAULT 5,
    quote_valid_days integer NOT NULL DEFAULT 7 CHECK (quote_valid_days BETWEEN 1 AND 90),
    CHECK (0 <= sales_discount_max AND sales_discount_max <= manager_discount_max
           AND manager_discount_max <= 90),
    CHECK (min_margin_pct BETWEEN 0 AND 90)
);

-- Tingkat harga berdasarkan jumlah per baris, misalnya eceran 1+, grosir 10+, partai 50+.
CREATE TABLE price_tiers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    name text NOT NULL,
    min_qty integer NOT NULL CHECK (min_qty >= 1),
    discount_pct numeric(5, 2) NOT NULL CHECK (discount_pct BETWEEN 0 AND 90),
    UNIQUE (tenant_id, min_qty),
    UNIQUE (tenant_id, name)
);

-- Kamus istilah untuk agent: "krt" berarti karton, "semen 50" berarti Semen Portland 50 kg.
CREATE TABLE glossary (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    term text NOT NULL,
    meaning text NOT NULL,
    UNIQUE (tenant_id, term)
);

-- ---------------------------------------------------------------- data penjualan
-- Foreign key menyertakan tenant_id sehingga baris tidak bisa menunjuk data tenant lain.

CREATE TABLE regions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    name text NOT NULL,
    UNIQUE (tenant_id, name),
    UNIQUE (tenant_id, id)
);

ALTER TABLE users
    ADD FOREIGN KEY (tenant_id, region_id) REFERENCES regions (tenant_id, id);

CREATE TABLE categories (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    name text NOT NULL,
    UNIQUE (tenant_id, name),
    UNIQUE (tenant_id, id)
);

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    sku text NOT NULL,
    name text NOT NULL,
    category_id bigint NOT NULL,
    unit text NOT NULL,
    unit_content text NOT NULL DEFAULT '',
    cost_price bigint NOT NULL CHECK (cost_price >= 0),
    base_price bigint NOT NULL CHECK (base_price >= cost_price),
    stock integer NOT NULL DEFAULT 0 CHECK (stock >= 0),
    attributes jsonb NOT NULL DEFAULT '{}',
    active boolean NOT NULL DEFAULT true,
    UNIQUE (tenant_id, sku),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, category_id) REFERENCES categories (tenant_id, id)
);

CREATE TABLE customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    name text NOT NULL,
    type text NOT NULL,
    city text NOT NULL DEFAULT '',
    region_id bigint NOT NULL,
    sales_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, region_id) REFERENCES regions (tenant_id, id),
    FOREIGN KEY (tenant_id, sales_id) REFERENCES users (tenant_id, id)
);

CREATE TABLE sales_targets (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    sales_id uuid NOT NULL,
    month date NOT NULL CHECK (extract(day FROM month) = 1),
    amount bigint NOT NULL CHECK (amount >= 0),
    UNIQUE (tenant_id, sales_id, month),
    FOREIGN KEY (tenant_id, sales_id) REFERENCES users (tenant_id, id)
);

CREATE TABLE invoices (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    number text NOT NULL,
    customer_id bigint NOT NULL,
    sales_id uuid NOT NULL,
    invoice_date date NOT NULL,
    total bigint NOT NULL CHECK (total >= 0),
    UNIQUE (tenant_id, number),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id),
    FOREIGN KEY (tenant_id, sales_id) REFERENCES users (tenant_id, id)
);
CREATE INDEX invoices_date ON invoices (tenant_id, invoice_date);

CREATE TABLE invoice_lines (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    invoice_id bigint NOT NULL,
    product_id bigint NOT NULL,
    qty integer NOT NULL CHECK (qty > 0),
    unit_price bigint NOT NULL CHECK (unit_price >= 0),
    unit_cost bigint NOT NULL CHECK (unit_cost >= 0),
    discount_pct numeric(5, 2) NOT NULL DEFAULT 0,
    line_total bigint NOT NULL CHECK (line_total >= 0),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES invoices (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, product_id) REFERENCES products (tenant_id, id)
);
CREATE INDEX invoice_lines_invoice ON invoice_lines (tenant_id, invoice_id);

CREATE TABLE audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    action text NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_tenant ON audit_log (tenant_id, created_at DESC);

-- ---------------------------------------------------------------- Row-Level Security

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'users', 'tenant_settings', 'price_tiers', 'glossary', 'regions', 'categories',
        'products', 'customers', 'sales_targets', 'invoices', 'invoice_lines', 'audit_log'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
            'WITH CHECK (tenant_id = current_tenant())', t);
        IF t <> 'users' THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app_rw', t);
        END IF;
    END LOOP;
END $$;

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenants USING (id = current_tenant());
GRANT SELECT ON tenants TO app_rw;
GRANT UPDATE (name, plan) ON tenants TO app_rw;

-- Akun dibuat dan password diganti oleh kode platform. Pengguna biasa tidak bisa membaca hash
-- password, bahkan milik tenant sendiri.
GRANT SELECT (id, tenant_id, email, name, role, region_id, disabled, created_at) ON users TO app_rw;
GRANT UPDATE (name, role, region_id, disabled) ON users TO app_rw;

-- sessions, invites, dan auth_events sengaja tidak diberikan ke app_rw.
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- ---------------------------------------------------------------- view analitik
-- View dijalankan dengan hak pemiliknya, jadi setiap view WAJIB menyaring current_tenant().
-- app_analytics hanya punya SELECT pada view ini, bukan pada tabel.

CREATE SCHEMA analytics;
GRANT USAGE ON SCHEMA analytics TO app_analytics;

CREATE VIEW analytics.sales_lines WITH (security_barrier) AS
SELECT
    i.invoice_date AS tanggal,
    date_trunc('month', i.invoice_date)::date AS bulan,
    i.number AS nomor_faktur,
    c.name AS pelanggan,
    c.type AS tipe_pelanggan,
    c.city AS kota,
    r.name AS wilayah,
    u.name AS sales,
    p.sku,
    p.name AS produk,
    k.name AS kategori,
    p.unit AS satuan,
    l.qty AS jumlah,
    l.unit_price AS harga_satuan,
    l.discount_pct AS diskon_persen,
    l.line_total AS pendapatan,
    l.unit_cost * l.qty AS biaya_pokok,
    l.line_total - l.unit_cost * l.qty AS margin
FROM invoice_lines l
JOIN invoices i ON i.tenant_id = l.tenant_id AND i.id = l.invoice_id
JOIN customers c ON c.tenant_id = i.tenant_id AND c.id = i.customer_id
JOIN regions r ON r.tenant_id = c.tenant_id AND r.id = c.region_id
JOIN users u ON u.tenant_id = i.tenant_id AND u.id = i.sales_id
JOIN products p ON p.tenant_id = l.tenant_id AND p.id = l.product_id
JOIN categories k ON k.tenant_id = p.tenant_id AND k.id = p.category_id
WHERE l.tenant_id = current_tenant();

CREATE VIEW analytics.invoices WITH (security_barrier) AS
SELECT
    i.number AS nomor_faktur,
    i.invoice_date AS tanggal,
    date_trunc('month', i.invoice_date)::date AS bulan,
    c.name AS pelanggan,
    c.type AS tipe_pelanggan,
    r.name AS wilayah,
    u.name AS sales,
    i.total
FROM invoices i
JOIN customers c ON c.tenant_id = i.tenant_id AND c.id = i.customer_id
JOIN regions r ON r.tenant_id = c.tenant_id AND r.id = c.region_id
JOIN users u ON u.tenant_id = i.tenant_id AND u.id = i.sales_id
WHERE i.tenant_id = current_tenant();

CREATE VIEW analytics.sales_targets WITH (security_barrier) AS
SELECT
    t.month AS bulan,
    u.name AS sales,
    r.name AS wilayah,
    t.amount AS target,
    COALESCE((
        SELECT sum(i.total) FROM invoices i
        WHERE i.tenant_id = t.tenant_id AND i.sales_id = t.sales_id
          AND date_trunc('month', i.invoice_date) = t.month
    ), 0) AS realisasi
FROM sales_targets t
JOIN users u ON u.tenant_id = t.tenant_id AND u.id = t.sales_id
LEFT JOIN regions r ON r.tenant_id = u.tenant_id AND r.id = u.region_id
WHERE t.tenant_id = current_tenant();

CREATE VIEW analytics.products WITH (security_barrier) AS
SELECT
    p.sku,
    p.name AS produk,
    k.name AS kategori,
    p.unit AS satuan,
    p.unit_content AS isi,
    p.base_price AS harga_dasar,
    p.stock AS stok,
    p.active AS aktif
FROM products p
JOIN categories k ON k.tenant_id = p.tenant_id AND k.id = p.category_id
WHERE p.tenant_id = current_tenant();

CREATE VIEW analytics.customers WITH (security_barrier) AS
SELECT
    c.name AS pelanggan,
    c.type AS tipe_pelanggan,
    c.city AS kota,
    r.name AS wilayah,
    u.name AS sales
FROM customers c
JOIN regions r ON r.tenant_id = c.tenant_id AND r.id = c.region_id
JOIN users u ON u.tenant_id = c.tenant_id AND u.id = c.sales_id
WHERE c.tenant_id = current_tenant();

GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO app_analytics;
