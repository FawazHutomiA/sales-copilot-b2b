# Tom Niaga

SaaS sales copilot AI untuk distributor B2B. Setiap perusahaan (tenant) punya katalog, satuan,
tingkat harga, aturan diskon, dan timnya sendiri. Sales menyusun penawaran lewat chat, diskon besar
disetujui manajer, dan manajer bertanya angka penjualan dalam bahasa sehari-hari.

**Status: F1 (inti penawaran tanpa AI).** Sudah ada: tenant, akun dan peran, undangan, isolasi data
dengan PostgreSQL Row-Level Security, view analitik, import CSV produk dan pelanggan, mesin harga
(tingkat harga, diskon tambahan, batas margin), dan draf penawaran. Tidak ada data demo: database
hanya berisi perusahaan yang mendaftar. Agent, persetujuan, PDF, dan analitik chat menyusul.

## Aturan harga

Setiap baris penawaran dihitung oleh `api/pricing.py`, satu-satunya tempat angka dihitung:

1. Tingkat harga dipilih dari jumlah (bawaan: Eceran 1+, Grosir 10+ −3%, Partai 50+ −6%).
2. Diskon tambahan dari sales dikenakan pada harga tingkat.
3. Diskon tambahan ≤ batas sales (bawaan 5%) langsung boleh; sampai batas manajer (12%) perlu
   persetujuan manajer jika dibuat sales; di atas itu ditolak.
4. Harga akhir di bawah harga pokok + margin minimum (5%) selalu ditolak.

Baris yang ditolak membuat penawaran tidak bisa disimpan. Sales tidak melihat harga pokok dan margin,
hanya pelanggannya sendiri, dan hanya penawarannya sendiri.

## Struktur

| Folder / file | Isi |
|---|---|
| `api/` | Backend FastAPI |
| `api/migrations/` | Skema SQL berurutan: tabel, RLS, role database, view analitik |
| `api/db.py` | Koneksi, migrasi, dan `as_tenant()` untuk transaksi atas nama satu tenant |
| `api/auth.py` | Daftar perusahaan, login, sesi, undangan, tim |
| `api/pricing.py` | Mesin harga: tingkat, diskon, batas margin (tanpa database) |
| `api/catalog.py` | Daftar dan import CSV produk serta pelanggan |
| `api/quotes.py` | Draf penawaran: hitung, simpan, ubah, hapus, nomor PN-YYMM-0001 |
| `api/fixtures.py`, `api/fixture_data.py` | Data uji fiktif dua tenant (FMCG dan bahan bangunan), hanya dipakai tes |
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
- Kode yang berjalan sebagai pemilik tabel (login, sesi, undangan, migrasi) sengaja sedikit dan
  ada di `auth.py` dan `db.py`.

## Menjalankan

Butuh Python 3.12+, Node 22 + pnpm, dan database PostgreSQL di Neon. Tidak ada database lokal.

1. Backend:

```bash
cd api && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt && cp -n .env.example .env
```

Isi `api/.env` lewat editor: `DATABASE_URL` dengan alamat koneksi database **khusus Tom Niaga** di
Neon. Jangan memakai database aplikasi lain (lihat bagian Tes).

2. Migrasi skema:

```bash
cd api && .venv/bin/python db.py
```

3. Frontend lalu jalankan keduanya (API di port 8010, web di port 3010):

```bash
cd web && pnpm install && pnpm dev
```

Buka http://localhost:3010 lalu daftarkan perusahaan.

## Tes

> **Peringatan:** tes memakai `DATABASE_URL` yang sama dengan aplikasi dan **menghapus seluruh isinya**
> (semua perusahaan, akun, dan data) setiap kali berjalan. Setelah selesai, database dibiarkan kosong
> dengan skema terbaru. Jangan jalankan tes jika ada data yang ingin disimpan.

Tes memakai PostgreSQL asli karena RLS tidak ada di SQLite. Sebagai pengaman, tes menolak berjalan
jika database berisi tabel yang bukan milik Tom Niaga, sehingga `.env` yang keliru menunjuk database
aplikasi lain tidak ikut terhapus.

```bash
cd api && .venv/bin/python -m unittest -v
```

| File | Isi |
|---|---|
| `test_isolation.py` | Setiap tabel hanya menampilkan tenant sendiri, tanpa tenant hasilnya kosong, tidak bisa menulis ke tenant lain, foreign key lintas tenant ditolak, role aplikasi dan analitik tidak bisa membaca rahasia atau tabel |
| `test_auth.py` | Daftar, login, batas gagal login, sesi, undangan sekali pakai, tim, nonaktifkan anggota |
| `test_api.py` | Header CSRF, cookie sesi, alur HTTP, dua tenant tidak saling melihat |
| `test_pricing.py` | Tingkat harga, diskon bertingkat, batas margin, pembulatan (tanpa database) |
| `test_catalog.py` | Import CSV (titik koma, format rupiah, semua-atau-tidak), harga pokok tersembunyi dari sales |
| `test_quotes.py` | Persetujuan per peran, aturan yang menolak simpan, nomor, akses sales, ubah dan hapus draf |
| `test_fixtures.py` | Data uji: akun, 12 bulan data dan target, total faktur cocok, pembuatan ulang yang aman |

## Tahapan

F0 fondasi (selesai) · F1 inti penawaran tanpa AI dan import CSV (selesai) · F2 agent penawaran · F3 persetujuan dan PDF ·
F4 analitik text-to-SQL dan dashboard · F5 onboarding dan import CSV · F6 pemakaian LLM dan kuota per
tenant · F7 evals · F8 deploy dan dokumentasi · F9 MCP (opsional).
