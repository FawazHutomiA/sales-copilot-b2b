-- Onboarding dan pengaturan perusahaan oleh owner.
-- Aturan, tingkat harga, dan kamus sudah ada sejak 001; di sini hanya penanda onboarding.

ALTER TABLE tenants
    ADD COLUMN template_applied_at timestamptz,
    ADD COLUMN onboarding_closed_at timestamptz;

GRANT UPDATE (industry, template_applied_at, onboarding_closed_at) ON tenants TO app_rw;
