"""Template bidang usaha: titik awal aturan, tingkat harga, dan kamus istilah.

Isi kamus sengaja hanya istilah umum (satuan dan singkatan), bukan nama produk, karena katalog tiap
perusahaan berbeda. Owner bisa mengubah semuanya di halaman Pengaturan.
"""

TEMPLATES = {
    "fmcg": {
        "name": "FMCG dan sembako",
        "description": "Makanan, minuman, dan kebutuhan harian untuk toko, minimarket, dan horeca.",
        "rules": {"sales_discount_max": 5, "manager_discount_max": 12, "min_margin_pct": 5, "quote_valid_days": 7},
        "tiers": [("Eceran", 1, 0), ("Grosir", 10, 3), ("Partai", 50, 6)],
        "glossary": [
            ("krt", "karton"), ("ktn", "karton"), ("dos", "dus"), ("bks", "bungkus"), ("rtg", "renteng"),
            ("btl", "botol"), ("klg", "kaleng"), ("sct", "saset"), ("migor", "minyak goreng"),
            ("skm", "susu kental manis"),
        ],
    },
    "bahan-bangunan": {
        "name": "Bahan bangunan",
        "description": "Semen, besi, cat, keramik, dan pipa untuk toko bangunan dan kontraktor.",
        "rules": {"sales_discount_max": 3, "manager_discount_max": 10, "min_margin_pct": 4, "quote_valid_days": 14},
        "tiers": [("Eceran", 1, 0), ("Toko", 20, 3), ("Proyek", 100, 5)],
        "glossary": [
            ("zak", "sak"), ("btg", "batang"), ("lbr", "lembar"), ("rol", "roll"), ("gln", "galon"),
            ("hebel", "bata ringan"), ("triplek", "plywood"), ("bendrat", "kawat bendrat"),
        ],
    },
    "umum": {
        "name": "Bidang lain",
        "description": "Mulai dari aturan bawaan dan kamus kosong, lalu sesuaikan sendiri.",
        "rules": {"sales_discount_max": 5, "manager_discount_max": 12, "min_margin_pct": 5, "quote_valid_days": 7},
        "tiers": [("Eceran", 1, 0), ("Grosir", 10, 3), ("Partai", 50, 6)],
        "glossary": [],
    },
}
