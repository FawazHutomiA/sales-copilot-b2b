-- Analitik: percakapan analitik, view penawaran, dan nomor faktur unik untuk import penjualan.

-- Percakapan asisten penawaran dan analitik disimpan di tabel yang sama, dibedakan oleh kind.
ALTER TABLE chat_threads
    ADD COLUMN kind text NOT NULL DEFAULT 'quote' CHECK (kind IN ('quote', 'analytics'));
DROP INDEX IF EXISTS chat_threads_recent;
CREATE INDEX chat_threads_recent ON chat_threads (tenant_id, user_id, kind, updated_at DESC);

-- Penawaran untuk analitik. Seperti view lain: wajib menyaring current_tenant().
CREATE VIEW analytics.quotes WITH (security_barrier) AS
SELECT
    q.number AS nomor_penawaran,
    q.status,
    q.created_at::date AS tanggal,
    date_trunc('month', q.created_at)::date AS bulan,
    c.name AS pelanggan,
    r.name AS wilayah,
    u.name AS sales,
    q.gross_total AS harga_dasar,
    q.discount_total AS potongan,
    q.total,
    q.valid_until AS berlaku_sampai
FROM quotes q
JOIN customers c ON c.tenant_id = q.tenant_id AND c.id = q.customer_id
JOIN regions r ON r.tenant_id = c.tenant_id AND r.id = c.region_id
JOIN users u ON u.tenant_id = q.tenant_id AND u.id = q.sales_id
WHERE q.tenant_id = current_tenant();

GRANT SELECT ON analytics.quotes TO app_analytics;
