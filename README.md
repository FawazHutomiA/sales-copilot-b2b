# Tom Niaga

SaaS sales copilot AI untuk distributor B2B (proyek portofolio, seluruh data fiktif). Setiap perusahaan
(tenant) punya katalog, satuan, tingkat harga, aturan diskon, dan timnya sendiri. Sales menyusun
penawaran lewat chat, diskon besar disetujui manajer, dan manajer bertanya angka penjualan dalam
bahasa sehari-hari.

**Status: F0 (fondasi).** Sudah ada: tenant, akun dan peran, undangan, isolasi data dengan
PostgreSQL Row-Level Security, data demo dua tenant, dan view analitik. Agent, penawaran, persetujuan,
PDF, dan analitik chat menyusul di fase berikutnya.

## Struktur

| Folder / file | Isi |
|---|---|
| `api/` | Backend FastAPI |
| `api/migrations/` | Skema SQL berurutan: tabel, RLS, role database, view analitik |
| `api/db.py` | Koneksi, migrasi, dan `as_tenant()` untuk transaksi atas nama satu tenant |
| `api/auth.py` | Daftar perusahaan, login, sesi, undangan, tim |
| `api/seed.py`, `api/seed_data.py` | Data demo PT Nusa Niaga (FMCG) dan CV Bangun Jaya (bahan bangunan) |
| `web/` | Frontend Next.js 16 + Tailwind 4 |

Browser hanya bicara ke Next.js; permintaan `/api/*` diteruskan ke FastAPI (`API_URL`), jadi cookie
sesi tetap satu origin.

## Model keamanan multi-tenant

- Semua tabel milik tenant punya `tenant_id`, dan foreign key menyertakan `tenant_id` sehingga baris
  tidak bisa menunjuk data tenant lain.
- Permintaan pengguna berjalan di `as_tenant()`: transaksi berganti ke role `app_rw` (bukan pemilik
  tabel) dan memasang `app.tenant_id` dari sesi server. Row-Level Security menyaring setiap query;
  tanpa tenant, hasilnya kosong.
- `app_rw` tidak bisa membaca hash password, sesi, undangan, atau catatan login.
- Analitik memakai role `app_analytics` yang hanya bisa `SELECT` pada view di skema `analytics`.
  Setiap view menyaring tenant aktif; role ini tidak punya akses ke tabel mana pun.
- Kode yang berjalan sebagai pemilik tabel (login, sesi, undangan, migrasi, seed) sengaja sedikit dan
  ada di `auth.py`, `db.py`, dan `seed.py`.

## Menjalankan di lokal

Butuh Python 3.12+, Node 22 + pnpm, dan PostgreSQL 14+.

1. Database lokal dengan Docker (atau PostgreSQL sendiri; buat database `niaga_dev` dan `niaga_test`):

```bash
docker compose up -d
```

2. Backend:

```bash
cd api && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt && cp -n .env.example .env
```

Isi `api/.env` lewat editor. Dengan Docker Compose di atas:
`DATABASE_URL=postgresql://niaga:niaga-lokal@127.0.0.1:54329/niaga_dev` dan
`TEST_DATABASE_URL=postgresql://niaga:niaga-lokal@127.0.0.1:54329/niaga_test`. Isi juga
`DEMO_PASSWORD` dengan password pilihan Anda untuk akun demo.

3. Migrasi dan data demo:

```bash
cd api && .venv/bin/python seed.py
```

Akun demo (password = `DEMO_PASSWORD`): `owner@`, `manager@`, dan `sales@` di domain
`nusa-niaga.test` dan `bangun-jaya.test`. Menjalankan `seed.py` lagi membuat ulang kedua tenant demo;
tenant hasil pendaftaran tidak tersentuh.

4. Frontend lalu jalankan keduanya (API di port 8010, web di port 3010):

```bash
cd web && pnpm install && pnpm dev
```

Buka http://localhost:3010.

## Tes

Tes memakai PostgreSQL asli karena RLS tidak ada di SQLite. `TEST_DATABASE_URL` harus database
khusus tes: isinya dihapus setiap tes berjalan.

```bash
cd api && .venv/bin/python -m unittest -v
```

`.venv/bin/python -m unittest` membaca `TEST_DATABASE_URL` dari terminal, bukan dari `.env`. Contoh:
`TEST_DATABASE_URL=postgresql://niaga:niaga-lokal@127.0.0.1:54329/niaga_test .venv/bin/python -m unittest`.

| File | Isi |
|---|---|
| `test_isolation.py` | Setiap tabel hanya menampilkan tenant sendiri, tanpa tenant hasilnya kosong, tidak bisa menulis ke tenant lain, foreign key lintas tenant ditolak, role aplikasi dan analitik tidak bisa membaca rahasia atau tabel |
| `test_auth.py` | Daftar, login, batas gagal login, sesi, undangan sekali pakai, tim, nonaktifkan anggota |
| `test_api.py` | Header CSRF, cookie sesi, alur HTTP, dua tenant tidak saling melihat |
| `test_seed.py` | Akun demo, 12 bulan data dan target, total faktur cocok, seed ulang hanya mengganti tenant demo |

## Tahapan

F0 fondasi (selesai) · F1 inti penawaran tanpa AI · F2 agent penawaran · F3 persetujuan dan PDF ·
F4 analitik text-to-SQL dan dashboard · F5 onboarding dan import CSV · F6 pemakaian LLM dan kuota per
tenant · F7 evals · F8 deploy dan dokumentasi · F9 MCP (opsional).
