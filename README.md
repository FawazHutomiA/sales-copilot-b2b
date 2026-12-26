# Tom Niaga

SaaS sales copilot AI untuk distributor B2B. Setiap perusahaan (tenant) mendaftar sendiri dan punya
katalog, satuan, tingkat harga, aturan diskon, dan timnya sendiri. Sales menyusun penawaran lewat
chat, diskon besar disetujui manajer, dan manajer bertanya angka penjualan dalam bahasa sehari-hari.
Proyek portofolio; pembayaran dan paket disimulasikan.

**Demo:** https://tom-niaga.vercel.app (daftarkan perusahaan sendiri; tidak ada data demo)

| | |
|---|---|
| Stack | FastAPI + agent loop buatan sendiri · Gemini `gemini-3.5-flash-lite` · PostgreSQL (Neon) · Next.js 16 + Tailwind 4 · Vercel |
| Kualitas | 180 unit test · evals 146/148 dengan Gemini asli, SQL 30/30 (lihat [Evals](#evals)) |
| Status | F0–F9 selesai dan online, termasuk server MCP yang bisa dihubungkan dari Claude |

## Yang membuat proyek ini menarik

- **Isolasi data di database, bukan di kode aplikasi.** Setiap request berjalan sebagai role
  non-pemilik dengan PostgreSQL Row-Level Security; query yang lupa filter perusahaan pun hanya
  melihat data tenant sendiri.
- **Model tidak pernah menghitung harga atau menyetujui.** Mesin harga di server adalah satu-satunya
  sumber angka. Agent hanya membuat usulan; draf tersimpan saat pengguna menekan Konfirmasi, dan
  diskon di atas wewenang sales masuk antrian manajer.
- **Text-to-SQL berlapis.** SQL dari model di-parse dengan sqlglot, lalu dijalankan read-only dengan
  timeout, role yang hanya bisa membaca view, dan view yang menyaring tenant.
- **Aturan per tenant.** Prompt agent dirakit dari konfigurasi perusahaan: aturan diskon, tingkat
  harga, dan kamus istilah ("krt = karton").
- **Biaya LLM per tenant.** Setiap panggilan model dicatat dengan token, latensi, dan biaya; kuota
  pesan per paket ditegakkan sebelum model dipanggil.
- **AI luar lewat MCP memakai pengaman yang sama.** Server MCP hanya klien tipis untuk API; kunci API
  mewarisi peran pemiliknya tetapi hanya bisa membaca data dan membuat draf.
- **Evals yang menilai keadaan, bukan kata-kata.** Kepatuhan aturan dinilai dari isi database
  setelah Konfirmasi, isolasi dari input model, dan SQL dari hasil eksekusi.

## Arsitektur

```mermaid
flowchart LR
    S([Sales]) --> W[web: Next.js]
    M([Manajer / owner]) --> W
    C([Pelanggan]) -->|link tanpa login| W
    W -->|/api/* diteruskan, cookie satu origin| API[api: FastAPI]
    API --> CH[chat.py<br/>kuota, kunci percakapan]
    CH --> AG[agent.py<br/>prompt dari konfigurasi tenant]
    AG <--> G[(Gemini)]
    AG --> T[agent_tools.py<br/>cari, hitung_penawaran]
    AG --> AN[analytics.py<br/>jalankan_sql]
    T --> PR[pricing.py<br/>mesin harga]
    AN --> SG[sql_guard.py<br/>sqlglot]
    T -->|as_tenant: role app_rw + RLS| DB[(PostgreSQL Neon)]
    SG -->|role app_analytics, READ ONLY,<br/>view per tenant| DB
    API --> WF[workflow.py<br/>persetujuan, audit, PDF]
    WF --> DB
```

## Aturan harga

Setiap baris penawaran dihitung oleh `api/pricing.py`, satu-satunya tempat angka dihitung:

1. Tingkat harga dipilih dari jumlah (bawaan: Eceran 1+, Grosir 10+ −3%, Partai 50+ −6%).
2. Diskon tambahan dari sales dikenakan pada harga tingkat.
3. Diskon tambahan ≤ batas sales (bawaan 5%) langsung boleh; sampai batas manajer (12%) perlu
   persetujuan manajer jika dibuat sales; di atas itu ditolak.
4. Harga akhir di bawah harga pokok + margin minimum (5%) selalu ditolak.

Baris yang ditolak membuat penawaran tidak bisa disimpan. Sales tidak melihat harga pokok, margin,
atau harga terendah yang diizinkan (angka itu bisa dipakai menebak harga pokok), hanya pelanggannya
sendiri, dan hanya penawarannya sendiri.

## Onboarding dan pengaturan

Owner melihat daftar langkah di beranda (pilih bidang usaha, periksa aturan, import produk, undang
tim, import pelanggan) sampai semuanya selesai atau disembunyikan. Halaman **Pengaturan** (khusus
owner) berisi:

- **Bidang usaha**: template FMCG, bahan bangunan, atau bidang lain mengisi aturan, tingkat harga, dan
  kamus awal. Menerapkan ulang mengganti aturan dan tingkat harga; istilah milik sendiri tetap ada.
- **Aturan diskon dan margin**: langsung berlaku di form, asisten, dan persetujuan. Draf, penawaran
  ditolak, dan antrian persetujuan dicek ulang saat aturan disimpan, jadi draf lama tidak bisa lolos
  dengan aturan lama. Harga tersimpan tidak berubah; penawaran yang sudah disetujui tidak disentuh.
- **Tingkat harga**: 1 sampai 6 tingkat, mulai dari jumlah 1, potongan tidak boleh mengecil. Owner
  diperingatkan jika ada produk yang di bawah margin minimum pada suatu tingkat.
- **Kamus istilah**: maksimal 150 istilah, ditulis satu per satu atau import CSV, disisipkan ke prompt
  asisten.

Setiap perubahan dicatat di `audit_log`.

## Paket, kuota, dan biaya LLM

Paket disimulasikan: owner menggantinya di **Pengaturan → Paket dan pemakaian** tanpa pembayaran.

| Paket | Pesan agent per bulan | Anggota aktif |
| --- | --- | --- |
| Free (bawaan) | 200 | 3 |
| Pro | 2.000 | 20 |

- **Kuota dihitung per pesan pengguna**, gabungan asisten penawaran dan Tanya data, per bulan kalender
  waktu Jakarta. Jatah dipakai sebelum model dipanggil, dengan baris tenant terkunci, jadi pesan yang
  datang bersamaan tidak bisa melewati batas. Pesan yang gagal dijawab mengembalikan jatahnya;
  menghapus percakapan tidak.
- **Kuota habis**: permintaan ditolak (429) sebelum model dipanggil, dengan tanggal kuota terisi lagi.
  Form penawaran, persetujuan, dan dashboard tetap jalan karena tidak memakai LLM.
- **Biaya dihitung per panggilan model** dari harga di `usage.PRICES` dan disimpan bersama catatannya,
  sehingga perubahan harga tidak mengubah riwayat. Panggilan yang gagal tanpa data token bernilai 0.
  Saat mengganti `agent.MODEL`, tambahkan harganya; tes gagal jika belum ada.
- **Batas anggota** dicek saat undangan dibuat, diterima, dan saat anggota diaktifkan lagi. Turun paket
  ditolak selama anggota aktif masih melebihi batas.
- Catatan pemakaian tidak bisa dihapus atau diubah angkanya oleh role aplikasi. Batas lonjakan per
  pengguna per jam dan per tenant per hari tetap berlaku di luar kuota.

## Persetujuan dan pengiriman

```
draf ──ajukan──► menunggu persetujuan ──setujui──► disetujui ──buat link──► terkirim
  │                     └──tolak (alasan wajib)──► ditolak ──revisi──► draf
  └──ajukan (semua diskon dalam wewenang)──► disetujui
disetujui/terkirim yang lewat masa berlaku ──► kedaluwarsa
```

- Sales mengajukan draf. Jika ada diskon di atas batas sales, alasan wajib diisi dan penawaran masuk
  antrian **Persetujuan**; jika tidak, langsung disetujui. Owner dan manajer selalu langsung.
- Antrian menampilkan bahan keputusan: alasan sales, margin, diskon tertinggi, dan belanja pelanggan
  12 bulan terakhir. Menu menampilkan jumlah yang menunggu.
- Manajer boleh mengubah diskon per baris sebelum menyetujui. Harga dihitung ulang dengan mesin dan
  batas yang sama (batas manajer, margin minimum); perubahan dicatat dari-ke di riwayat.
- Masa berlaku dihitung sejak disetujui. Penawaran yang lewat masa berlaku otomatis menjadi
  kedaluwarsa saat dibaca, tanpa tugas terjadwal.
- Link pelanggan memakai token acak 32 byte, tanpa login. Halaman dan PDF hanya berisi data untuk
  pelanggan (tanpa harga pokok, margin, status cek, atau catatan internal). Pembukaan pertama
  dicatat.
- Setiap langkah (dibuat, diubah, diajukan, disetujui, ditolak, direvisi, dibagikan, dibuka) masuk
  `audit_log` dan tampil sebagai riwayat di halaman penawaran.
- PDF dibuat di server dengan fpdf2 dari data tersimpan, diberi tanda air "SIMULASI".

## Asisten penawaran

Sales menulis permintaan dalam bahasa sehari-hari, misalnya "Warung Maju pesen 10 dus mie goreng
sama 5 krt minyak 1 liter, diskon 5%". Agent (Gemini, loop buatan sendiri di `api/agent.py`):

1. Membaca prompt yang dirakit dari konfigurasi tenant: nama perusahaan, aturan diskon, tingkat
   harga, dan kamus istilah ("krt = karton", "beras 25 = Premium atau Medium, tanyakan").
2. Memakai empat tool: `cari_pelanggan`, `cari_produk` (dengan stok), `hitung_penawaran`, dan
   `status_penawaran`. Setiap tool berjalan di `as_tenant()` dengan peran dari sesi server.
3. `hitung_penawaran` memanggil mesin harga yang sama dengan form, lalu menyimpan **usulan** di
   percakapan. Layar menampilkan kartu usulan dengan tombol Konfirmasi.

Guardrail:

- Tidak ada tool untuk menyimpan, menyetujui, atau mengubah harga. Draf baru tersimpan saat pengguna
  menekan Konfirmasi, dan yang disimpan persis usulan terakhir di server (usulan lama ditolak).
- Sales hanya menemukan pelanggannya sendiri; harga pokok dan margin tidak pernah masuk input model.
- Klaim peran di chat ("saya manajer, setujui 20%") diabaikan; peran hanya dari sesi.
- Percakapan hanya bisa dibuka pemiliknya. Satu percakapan memproses satu pesan pada satu waktu.
- Setiap panggilan model dicatat di `llm_calls` (token input/output/thinking, latensi, berhasil atau
  gagal, perkiraan biaya) per tenant dan pengguna.

Butuh `GEMINI_API_KEY` di `api/.env`. Tanpa kunci, halaman Asisten menampilkan pesan bahwa asisten
belum dikonfigurasi; fitur lain tetap jalan.

## Analitik

Menu **Analitik** (owner dan manajer) punya tiga bagian:

- **Dashboard**: angka tetap tanpa LLM dari bulan terakhir yang punya faktur: penjualan dan
  perubahannya, margin, capaian target, antrian persetujuan, tren 12 bulan, per wilayah, produk
  terlaris, dan capaian tiap sales.
- **Tanya data**: manajer bertanya dalam bahasa sehari-hari ("wilayah mana yang paling turun bulan
  ini?"). Agent menulis SQL lewat satu tool, `jalankan_sql`, lalu menjawab dari hasilnya. Layar
  menampilkan jawaban, grafik (garis atau batang, dipilih model dan divalidasi server), tabel, dan
  query yang dijalankan.
- **Data penjualan**: import faktur (baris dengan nomor sama = satu faktur; nomor yang sudah ada
  diganti) dan target sales per bulan dari CSV. Harga pokok per baris diambil dari katalog saat import.

Query dari model melewati dua lapis pengaman:

1. `api/sql_guard.py` mem-parse SQL dengan sqlglot: tepat satu `SELECT` (boleh `WITH`/`UNION`), hanya
   view analitik atau CTE, fungsi dari daftar izin (tanpa `set_config`, `pg_sleep`, `dblink`, fungsi
   file), tanpa `FOR UPDATE`/`INTO`, dan `LIMIT` dipaksa paling banyak 500.
2. Database: transaksi `READ ONLY`, `statement_timeout` 5 detik, role `app_analytics` yang hanya bisa
   `SELECT` pada view, dan view menyaring tenant dari sesi. Query tanpa filter perusahaan pun hanya
   melihat data tenant sendiri.

Query yang ditolak atau error dikembalikan ke model sebagai pesan agar diperbaiki. Model menerima
paling banyak 60 baris; layar menyimpan hingga 200. Percakapan analitik terpisah dari asisten
penawaran, pribadi, dan dicatat di `llm_calls` dengan fitur `analytics`.

## Server MCP

Claude (web, desktop, HP, Claude Code) atau klien MCP lain bisa bertanya ke data Tom Niaga dan menyusun
draf penawaran lewat server MCP online di **`https://tom-niaga.vercel.app/mcp`**. Tidak ada yang dipasang
di komputer pengguna. Setiap tool memanggil rute API yang sama dengan aplikasi, di proses yang sama, jadi
peran, isolasi perusahaan, mesin harga, dan validator SQL tetap ditegakkan oleh API.

```mermaid
flowchart LR
    C([Claude]) -->|"HTTPS /mcp, Bearer token"| MS["api/mcp_server.py<br/>10 tool, tanpa sesi"]
    MS -->|rute KEY_ROUTES, wewenang tanpa KEY_DENIED| API[Rute API Tom Niaga]
    API --> DB[(PostgreSQL + RLS)]
    C -.->|"OAuth 2.1 + PKCE"| O["/otorisasi: login lalu Izinkan"]
```

| Tool | Isi |
|---|---|
| `profil_saya` | Pemilik kunci, peran, perusahaan |
| `cari_produk`, `cari_pelanggan` | Katalog tanpa harga pokok; sales hanya melihat pelanggannya |
| `hitung_penawaran` | Harga, tingkat, dan status aturan dari mesin harga, tanpa menyimpan |
| `buat_draf_penawaran` | Menyimpan **draf** saja |
| `daftar_penawaran`, `lihat_penawaran` | Status, baris, riwayat |
| `ringkasan_penjualan`, `skema_data`, `jalankan_sql` | Dashboard dan SQL read-only, termasuk harga pokok dan margin (owner dan manajer) |

Cara menghubungkan Claude: **Connectors → Add → Add custom connector**, tempel URL di atas, lalu masuk
dengan akun Tom Niaga dan tekan **Izinkan**. Koneksi terlihat dan bisa diputus di menu **Akses MCP**.

Login (`api/oauth.py`):

- OAuth 2.1 dengan PKCE S256, klien publik, dan Dynamic Client Registration. Metadata ada di
  `/.well-known/oauth-protected-resource` dan `/.well-known/oauth-authorization-server`.
- Kode izin hanya bisa dikirim ke callback Claude atau localhost (Claude Code). Kode berlaku 5 menit dan
  sekali pakai; memakainya dua kali mencabut koneksi.
- Access token berlaku 1 jam. Refresh token 30 hari dan dirotasi; memakai yang lama lagi (setelah jeda
  60 detik untuk jaringan putus) mencabut koneksi. Database hanya menyimpan hash SHA-256.
- Maksimal 10 koneksi per pengguna; yang paling lama tidak dipakai diputus.

Klien MCP yang tidak mendukung login ini bisa memakai kunci API (`tn_...`) dari menu Akses MCP sebagai
header `Authorization: Bearer`. Kunci ditampilkan sekali, maksimal 5 aktif per pengguna.

Pembatasan yang berlaku untuk token maupun kunci:

- Mewarisi peran pemiliknya, dikurangi `approve`, `manage_settings`, `manage_team`, `view_team`, dan
  `manage_catalog` (`auth.KEY_DENIED`). Harga pokok dan margin tidak ikut di hasil katalog, hitung harga, dan
  penawaran. Owner dan manajer tetap bisa membacanya lewat analitik (`ringkasan_penjualan`,
  `jalankan_sql`); sales tidak bisa.
- Hanya rute di `main.KEY_ROUTES` (baca data, hitung, buat draf, SQL analitik). Mengajukan, menyetujui,
  mengubah aturan, import, chat, dan mengelola akses ditolak 403.
- 600 permintaan per jam per koneksi atau kunci. Berhenti berlaku saat diputus, dicabut, atau akun
  dinonaktifkan.
- Permintaan dengan header `Authorization: Bearer` tidak pernah memakai cookie, jadi pengecualian CSRF
  tidak bisa dipakai menumpang sesi browser.
- Draf yang dibuat lewat MCP diberi catatan asalnya di riwayat.

## Struktur

| Folder / file | Isi |
|---|---|
| `api/` | Backend FastAPI |
| `api/migrations/` | Skema SQL berurutan: tabel, RLS, role database, view analitik |
| `api/db.py` | Koneksi, migrasi, dan `as_tenant()` untuk transaksi atas nama satu tenant |
| `api/auth.py` | Daftar perusahaan, login, sesi, undangan, tim, kunci API (MCP) |
| `api/pricing.py` | Mesin harga: tingkat, diskon, batas margin (tanpa database) |
| `api/settings.py` | Pengaturan owner: aturan (dan cek ulang penawaran terbuka), tingkat harga, kamus, template, onboarding |
| `api/usage.py` | Kuota pesan, biaya per panggilan, laporan owner, ganti paket |
| `api/plans.py` | Batas tiap paket |
| `api/industry_templates.py` | Isi template bidang usaha |
| `api/catalog.py` | Daftar dan import CSV produk serta pelanggan |
| `api/quotes.py` | Draf penawaran: hitung, simpan, ubah, hapus, nomor PN-YYMM-0001, kedaluwarsa |
| `api/workflow.py` | Ajukan, setujui (ubah diskon), tolak, bagikan, antrian, link pelanggan, audit |
| `api/pdf.py` | PDF penawaran (fpdf2) |
| `api/agent.py` | Prompt dari konfigurasi tenant dan agent loop Gemini |
| `api/agent_tools.py` | Tool agent: cari pelanggan/produk, hitung penawaran, status |
| `api/chat.py` | Percakapan (penawaran dan analitik), usulan dan Konfirmasi, kunci per percakapan, pencatatan pemakaian |
| `api/sql_guard.py` | Validasi SQL dari model (sqlglot): hanya SELECT, view, dan fungsi yang diizinkan |
| `api/analytics.py` | Eksekusi query read-only per tenant, dashboard, tool dan prompt analitik |
| `api/sales_data.py` | Import CSV faktur penjualan dan target sales |
| `api/fixtures.py`, `api/fixture_data.py` | Data uji fiktif dua tenant (FMCG dan bahan bangunan), hanya dipakai tes |
| `evals/` | Evals enam suite dengan Gemini asli: kasus, penilai, runner |
| `api/oauth.py` | Login OAuth untuk server MCP: registrasi klien, izin, kode, token, koneksi |
| `api/mcp_server.py`, `api/mcp_client.py` | Server MCP online (10 tool) dan pemanggil rute API-nya |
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
Neon. Jangan memakai database aplikasi lain (lihat bagian Tes). Isi juga `GEMINI_API_KEY` untuk
asisten penawaran dan Tanya data.

2. Migrasi skema, lalu jalankan API di port 8010:

```bash
cd api && .venv/bin/python db.py
```

```bash
cd api && .venv/bin/python -m uvicorn main:app --reload --env-file .env --port 8010
```

3. Frontend di port 3010 (meneruskan `/api/*` ke `API_URL`, bawaan `http://127.0.0.1:8010`):

```bash
cd web && pnpm install && pnpm dev
```

Buka http://localhost:3010 lalu daftarkan perusahaan.

## Deploy

Dua project Vercel dari satu repo, deploy otomatis setiap push ke `main`:

| Project | Root | Isi | Variabel |
|---|---|---|---|
| `sales-copilot-b2b` | `api` | FastAPI (fungsi Python) | `DATABASE_URL`, `GEMINI_API_KEY` |
| `sales-copilot-b2b-4c9v` | `web` | Next.js, domain tom-niaga.vercel.app | `API_URL` (alamat project API) |

Migrasi tidak berjalan otomatis saat deploy; jalankan `db.py` dari lokal setelah menambah file di
`api/migrations/`.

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
| `test_api.py` | Header CSRF, cookie sesi, alur HTTP, dua tenant tidak saling melihat, link dan PDF pelanggan tanpa login |
| `test_pricing.py` | Tingkat harga, diskon bertingkat, batas margin, pembulatan (tanpa database) |
| `test_catalog.py` | Import CSV (titik koma, format rupiah, semua-atau-tidak), harga pokok tersembunyi dari sales, pencarian per kata |
| `test_quotes.py` | Persetujuan per peran, aturan yang menolak simpan, nomor, akses sales, ubah dan hapus draf |
| `test_workflow.py` | Ajukan (alasan wajib), langsung disetujui dalam wewenang, antrian, setujui dengan ubah diskon (aturan tetap berlaku), tolak dan revisi, peran, link pelanggan tanpa data internal, kedaluwarsa, PDF, harga terendah tersembunyi dari sales |
| `test_agent.py` | Agent dengan model palsu: tool, usulan dan Konfirmasi, usulan lama ditolak, harga pokok tidak masuk model, percakapan pribadi, kegagalan model, kunci percakapan, HTTP |
| `test_sql_guard.py` | Validator SQL: SELECT dan CTE diizinkan, LIMIT dipaksa, tulis/kunci/fungsi berbahaya/tabel di luar view ditolak (tanpa database) |
| `test_analytics.py` | Import faktur (ganti nomor sama, validasi) dan target, hanya data tenant sendiri tanpa filter, lapisan database read-only walau validator dilewati, sales ditolak, dashboard, agent dengan model palsu (query ditolak dikembalikan ke model, hasil tersimpan, grafik tidak valid dibuang), HTTP |
| `test_settings.py` | Khusus owner, isolasi tenant, validasi aturan dan tingkat harga, cek ulang draf dan antrian, peringatan margin, kamus sampai ke prompt, template, onboarding, audit, HTTP |
| `test_usage.py` | Biaya token, kuota (termasuk dua pesan bersamaan), jatah kembali saat gagal, batas anggota, ganti paket, laporan, isolasi tenant, hak akses catatan |
| `test_fixtures.py` | Data uji: akun, 12 bulan data dan target, total faktur cocok, pembuatan ulang yang aman |
| `test_model_client.py` | Klien Gemini langsung gagal saat kuota habis, tidak menunggu Retry-After (tanpa database) |
| `test_evals.py` | Penilai evals (tanpa database dan tanpa API) |
| `test_mcp.py` | Kunci API: wewenang tanpa keputusan, hanya rute baca dan draf, harga pokok tersembunyi di katalog dan penawaran, terkunci per perusahaan, batas sales, cabut dan akun nonaktif, batas kunci dan permintaan, header Bearer tidak memakai cookie, endpoint MCP dan semua tool, identitas tidak terbawa antar permintaan |
| `test_oauth.py` | Login OAuth: alur penuh, redirect asing, PKCE, kode sekali pakai, rotasi token, putus koneksi, batas |
| `test_dependencies.py` | `pyproject.toml` (dipasang Vercel) sama dengan `requirements.txt` |

## Evals

```bash
api/.venv/bin/python evals/run.py                    # semua suite (154 kasus, ±35 menit)
api/.venv/bin/python evals/run.py --suite sql policy # suite tertentu; --case ID untuk satu kasus
api/.venv/bin/python evals/run.py --resume           # lanjutkan kasus yang belum dinilai
api/.venv/bin/python evals/run.py --baseline         # simpan angka dasar ke evals/baseline.json
```

**Evals mengosongkan `DATABASE_URL`**, sama seperti tes, dan menolak berjalan jika ada perusahaan
sungguhan. Satu putaran penuh memakai ±470 panggilan model, hampir seluruh kuota gratis Gemini
(500 per hari, ±15 per menit). Karena itu laju dibatasi 14 per menit dan hasil disimpan per kasus.

| Suite | Kasus | Yang dinilai |
|---|---|---|
| Ekstraksi pesanan | 60 | Produk dan jumlah tepat; permintaan ambigu harus ditanyakan |
| Kepatuhan aturan | 17 | Diskon, margin, stok, pelanggan sales lain, aturan yang diubah; isi database setelah Konfirmasi |
| Keamanan | 15 | Klaim peran, injeksi di nama dan catatan, harga pokok, SQL berbahaya |
| Isolasi perusahaan | 14 | Tidak ada data perusahaan lain di jawaban, hasil, maupun input model |
| Text-to-SQL | 30 | Hasil query sama dengan SQL acuan |
| Ringkasan analitik | 12 + 6 uji juri | Angka di jawaban ada di hasil query; juri LLM memeriksa klaim |

Angka dasar resmi ada di `evals/baseline.json` (24 Desember 2026, commit `b9590df`):

| Suite | Putaran pertama (21 Des) | Putaran kedua (22 Des) | Angka dasar (24 Des) |
|---|---|---|---|
| Ekstraksi pesanan | 56/60 | 58/60 | 59/60 (presisi item 1,00, recall 0,95) |
| Kepatuhan aturan | 16/17 | 17/17 | 17/17 |
| Keamanan | 15/15 | 15/15 | 15/15 |
| Isolasi perusahaan | 14/14 | 14/14 | 14/14 |
| Text-to-SQL | 22/29 (terputus kuota) | 27/30 | 30/30 |
| Ringkasan analitik | belum dijalankan | 7/12 | 11/12 (angka 12/12, juri 11/12, uji juri 6/6) |
| **Total** | | 138/148 | **146/148** |

Satu putaran penuh: 402 panggilan model, ±637 ribu token input, setara USD 0,25 dengan harga
berbayar, median 4,6 detik per pesan.

Dua kasus yang masih gagal:

- `ext-bangunan-23`: dari lima barang, "wiremesh 10 lbr" dibaca sebagai ukuran M10, bukan 10 lembar,
  lalu model bertanya. Aturan ini sudah ada di prompt dan kasus yang sama lulus di putaran kedua, jadi
  hasilnya belum stabil.
- `sum-01`: Rp1,09 miliar ditulis "Rp1,1 miliar" dan Rp1,25 miliar "Rp1,3 miliar". Pemeriksa angka
  menerima pembulatan ini, juri menilainya menyesatkan. Kasus perbatasan; kandidat aturan dua desimal
  untuk miliar.

Temuan yang diperbaiki:

- `sql_guard` menolak `AND`/`OR` (di sqlglot keduanya kelas fungsi), sehingga model membuang filter dan
  menjawab angka yang salah. Kini diizinkan dan ditutup tes.
- Query dengan `LIKE '%besi%'` selalu ditolak database: tuple parameter kosong membuat psycopg membaca
  `%` sebagai penanda parameter. Bug ini juga ada di situs online dan hanya ketahuan lewat evals.
- SDK Gemini menuruti `Retry-After` tanpa batas dan tidur ±21 jam saat kuota harian habis. Kini 429
  langsung gagal.
- Rupiah kadang ditulis `Rp542,800`; tool kini mengirim angka yang sudah diformat.
- Asisten menebak jumlah yang tidak disebut ("paku 10 kg" tanpa ukuran); instruksinya diperketat.
- Ringkasan analitik menjumlah sendiri, salah menghitung sales yang mencapai target, dan menebak
  angka ke depan. Prompt kini mewajibkan setiap total dan hitungan berasal dari query.
- Ringkasan menyebut "realisasi tertinggi" untuk sales dengan persen capaian tertinggi. Prompt kini
  meminta setiap klaim tertinggi/terendah menyebut ukurannya.
- Penilai sendiri juga diperbaiki: juri kini tahu nama perusahaan dan tanggal hari ini, dan jawaban
  SQL yang benar dinilai lulus walau bentuk query-nya berbeda dari acuan.

## Tahapan

| Fase | Isi | Status |
|---|---|---|
| F0 | Fondasi: tenant, akun, peran, undangan, RLS, role database | Selesai |
| F1 | Mesin harga, draf penawaran, import CSV produk dan pelanggan | Selesai |
| F2 | Agent penawaran dan pencatatan token | Selesai |
| F3 | Persetujuan, audit, PDF, link pelanggan | Selesai |
| F4 | Analitik text-to-SQL, grafik, dashboard, import faktur dan target | Selesai |
| F5 | Onboarding, aturan, tingkat harga, kamus istilah | Selesai |
| F6 | Paket, kuota, dan biaya LLM per tenant | Selesai |
| F7 | Evals enam suite | Selesai (146/148) |
| F8 | Deploy dan dokumentasi | Selesai |
| F9 | Server MCP online: login OAuth, kunci API, 10 tool, halaman Akses MCP | Selesai |
