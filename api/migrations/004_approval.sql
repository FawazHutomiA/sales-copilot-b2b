-- Alur pengajuan, persetujuan, dan pengiriman penawaran.
--
-- draft --ajukan--> pending_approval --setujui--> approved --bagikan link--> sent
--   |                     '--tolak--> rejected --revisi--> draft
--   '--ajukan (dalam wewenang)--> approved
-- approved/sent yang lewat valid_until menjadi expired.

ALTER TABLE quotes
    ADD COLUMN submitted_at timestamptz,
    -- Alasan diskon dari sales saat mengajukan; dibaca manajer di antrian persetujuan.
    ADD COLUMN submit_note text NOT NULL DEFAULT '',
    ADD COLUMN decided_by uuid,
    ADD COLUMN decided_at timestamptz,
    ADD COLUMN decision_note text NOT NULL DEFAULT '',
    -- Link untuk pelanggan tanpa login. Token acak 32 byte; dibuat saat penawaran dibagikan.
    ADD COLUMN share_token text UNIQUE,
    ADD COLUMN sent_at timestamptz,
    ADD COLUMN viewed_at timestamptz,
    ADD FOREIGN KEY (tenant_id, decided_by) REFERENCES users (tenant_id, id);

CREATE INDEX quotes_pending ON quotes (tenant_id, submitted_at) WHERE status = 'pending_approval';
