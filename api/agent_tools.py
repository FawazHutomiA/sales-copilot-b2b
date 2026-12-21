"""Tool yang boleh dipanggil agent penawaran.

Prinsip:
  * Setiap tool membuka transaksi as_tenant sendiri, jadi RLS berlaku dan tidak ada transaksi yang
    terbuka selama model berpikir.
  * Peran berasal dari sesi server. Sales hanya melihat pelanggan dan penawarannya sendiri, dan tidak
    pernah melihat harga pokok atau margin, baik di layar maupun di input model.
  * Tidak ada tool untuk menyimpan, menyetujui, atau mengubah harga dan aturan. hitung_penawaran
    hanya menyimpan usulan; draf baru tersimpan saat pengguna menekan tombol Konfirmasi.
"""

import re
import unicodedata

import quotes
from auth import AppError, allowed
from catalog import customer_scope
from db import as_tenant
from pricing import fmt_rupiah

MAX_RESULTS = 8
STOPWORDS = {"dan", "yang", "untuk", "atau", "minta", "mau", "pesan", "beli", "sama", "dengan", "isi"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _tokens(query: str) -> list[str]:
    return [t for t in normalize(query).split() if t not in STOPWORDS][:8]


def _score(tokens: list[str], text: str) -> int:
    words = text.split()
    score = 0
    for token in tokens:
        if token in words:
            score += 3
        elif any(w.startswith(token) for w in words):
            score += 2
        elif len(token) >= 3 and token in text:
            score += 1
    return score


class QuoteTools:
    def __init__(self, conn, user: dict):
        self.conn = conn
        self.user = user
        self.proposal: dict | None = None  # diisi hitung_penawaran, disimpan ke percakapan

    # ------------------------------------------------------------ pencarian

    def cari_pelanggan(self, kata_kunci: str) -> dict:
        tokens = _tokens(kata_kunci)
        if not tokens:
            return {"error": "Sebutkan nama pelanggan"}
        scope, params = customer_scope(self.user)
        with as_tenant(self.conn, self.user["tenant_id"]):
            rows = self.conn.execute(
                "SELECT c.id, c.name, c.type, c.city FROM customers c "
                f"WHERE {scope} ORDER BY c.name",
                params,
            ).fetchall()
        ranked = sorted(
            ((_score(tokens, normalize(f"{r['name']} {r['city']}")), r) for r in rows),
            key=lambda x: (-x[0], x[1]["name"]),
        )
        found = [
            {"customer_id": r["id"], "nama": r["name"], "tipe": r["type"], "kota": r["city"]}
            for s, r in ranked if s >= 2
        ][:MAX_RESULTS]
        note = None
        if not found and self.user["role"] == "sales":
            note = "Sales hanya bisa memakai pelanggan yang dipegangnya."
        return {"hasil": found, **({"catatan": note} if note else {})}

    def cari_produk(self, kata_kunci: str) -> dict:
        tokens = _tokens(kata_kunci)
        if not tokens:
            return {"error": "Sebutkan nama produk"}
        with as_tenant(self.conn, self.user["tenant_id"]):
            rows = self.conn.execute(
                "SELECT p.id, p.sku, p.name, c.name AS category, p.unit, p.unit_content, "
                "p.base_price, p.stock FROM products p JOIN categories c ON c.id = p.category_id "
                "WHERE p.active"
            ).fetchall()
        ranked = sorted(
            ((_score(tokens, normalize(f"{r['name']} {r['sku']} {r['category']} {r['unit_content']}")), r)
             for r in rows),
            key=lambda x: (-x[0], len(x[1]["name"])),
        )
        best = ranked[0][0] if ranked else 0
        found = [
            {"product_id": r["id"], "sku": r["sku"], "nama": r["name"], "satuan": r["unit"],
             "isi": r["unit_content"], "harga_dasar": fmt_rupiah(r["base_price"]), "stok": r["stock"]}
            for s, r in ranked if s >= 2 and s >= best - 2
        ][:MAX_RESULTS]
        return {"hasil": found}

    # ------------------------------------------------------------ hitung dan usulan

    def hitung_penawaran(self, customer_id: int, baris: list, catatan: str = "") -> dict:
        lines = []
        for item in baris or []:
            if not isinstance(item, dict):
                return {"error": "Setiap baris berisi product_id, jumlah, dan diskon_persen"}
            lines.append({
                "product_id": item.get("product_id"),
                "qty": item.get("jumlah"),
                "discount_pct": item.get("diskon_persen") or 0,
            })
        try:
            with as_tenant(self.conn, self.user["tenant_id"]):
                result = quotes._price(self.conn, self.user, customer_id, lines)
                stock = {
                    r["id"]: r["stock"] for r in self.conn.execute(
                        "SELECT id, stock FROM products WHERE id = ANY(%s)",
                        ([line["product_id"] for line in result["lines"]],),
                    ).fetchall()
                }
            note = quotes._clean_note(catatan)
        except AppError as e:
            return {"error": e.message}

        public = quotes._public(result, self.user)
        warnings = []
        for line in public["lines"]:
            available = stock.get(line["product_id"], 0)
            line["stok"] = available
            if line["qty"] > available:
                warnings.append(f"{line['name']}: diminta {line['qty']} {line['unit']}, stok {available}.")
        blocked = [line for line in public["lines"] if line["status"] == "rejected"]
        self.proposal = {
            "customer": public["customer"],
            "lines": [{k: line[k] for k in ("product_id", "qty", "extra_discount_pct")} for line in result["lines"]],
            "note": note,
            "preview": {**public, "stock_warnings": warnings},
            "can_save": not blocked,
        }
        return {
            "pelanggan": public["customer"]["name"],
            "baris": [
                {
                    "produk": f"{line['name']} ({line['sku']})",
                    "jumlah": f"{line['qty']} {line['unit']}",
                    "tingkat": line["tier_name"],
                    "potongan_tingkat_persen": line["tier_discount_pct"],
                    "diskon_tambahan_persen": line["extra_discount_pct"],
                    "harga_satuan": fmt_rupiah(line["unit_price"]),
                    "subtotal": fmt_rupiah(line["line_total"]),
                    "status": line["status"],
                    **({"alasan": line["reason"]} if line["reason"] else {}),
                }
                for line in public["lines"]
            ],
            "total": fmt_rupiah(public["summary"]["total"]),
            "potongan_total": fmt_rupiah(public["summary"]["discount_total"]),
            "perlu_persetujuan_manajer": public["needs_approval"],
            "bisa_disimpan": not blocked,
            "peringatan_stok": warnings,
            "berlaku_hari": public["valid_days"],
        }

    def status_penawaran(self, nomor: str) -> dict:
        nomor = (nomor or "").strip().upper()
        scope, params = quotes._scope(self.user)
        with as_tenant(self.conn, self.user["tenant_id"]):
            row = self.conn.execute(
                "SELECT q.number, q.status, q.check_status, q.total, q.valid_until, c.name AS customer "
                f"FROM quotes q JOIN customers c ON c.id = q.customer_id WHERE {scope} AND q.number = %s",
                (*params, nomor),
            ).fetchone()
        if not row:
            return {"error": f"Penawaran {nomor or '(kosong)'} tidak ditemukan atau bukan milik Anda"}
        return {
            "nomor": row["number"], "pelanggan": row["customer"], "status": row["status"],
            "pemeriksaan_aturan": row["check_status"], "total": fmt_rupiah(row["total"]),
            "berlaku_sampai": row["valid_until"].isoformat(),
        }

    # ------------------------------------------------------------ pintu masuk

    def run(self, name: str, arguments: dict) -> dict:
        """Satu-satunya pintu pemanggilan tool dari agent."""
        tools = {
            "cari_pelanggan": self.cari_pelanggan,
            "cari_produk": self.cari_produk,
            "hitung_penawaran": self.hitung_penawaran,
            "status_penawaran": self.status_penawaran,
        }
        if name not in tools:
            return {"error": f"Tool tidak dikenal: {name}"}
        if not allowed(self.user, "quote"):
            return {"error": "Tidak punya akses ke penawaran"}
        try:
            return tools[name](**(arguments or {}))
        except (TypeError, ValueError) as e:
            return {"error": f"Argumen tidak valid: {e}"}


def _tool(name: str, description: str, properties: dict, required: list | None = None) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": required if required is not None else list(properties)},
    }


TOOL_DECLARATIONS = [
    _tool("cari_pelanggan", "Cari pelanggan berdasarkan nama atau kota. Mengembalikan customer_id.",
          {"kata_kunci": {"type": "string", "description": "Nama pelanggan, boleh sebagian"}}),
    _tool("cari_produk",
          "Cari produk di katalog berdasarkan nama, merek, ukuran, atau SKU. Mengembalikan "
          "product_id, satuan jual, isi per satuan, harga dasar, dan stok. Panggil sekali per produk.",
          {"kata_kunci": {"type": "string", "description": "Nama produk sesudah istilah kamus diterjemahkan"}}),
    _tool(
        "hitung_penawaran",
        "Hitung harga, tingkat, diskon, dan pemeriksaan aturan untuk satu penawaran, lalu tampilkan "
        "sebagai usulan dengan tombol Konfirmasi di layar pengguna. Tidak menyimpan apa pun. "
        "Panggil ulang dengan isi lengkap setiap kali penawaran berubah.",
        {
            "customer_id": {"type": "integer", "description": "Dari cari_pelanggan"},
            "baris": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "product_id": {"type": "integer", "description": "Dari cari_produk"},
                        "jumlah": {"type": "integer", "description": "Jumlah dalam satuan jual produk"},
                        "diskon_persen": {"type": "number",
                                          "description": "Diskon tambahan yang diminta, 0 jika tidak ada"},
                    },
                    "required": ["product_id", "jumlah", "diskon_persen"],
                },
            },
            "catatan": {"type": "string", "description": "Catatan untuk penawaran, boleh kosong"},
        },
        required=["customer_id", "baris"],
    ),
    _tool("status_penawaran", "Lihat status penawaran berdasarkan nomornya, misalnya PN-2612-0003.",
          {"nomor": {"type": "string", "description": "Nomor penawaran"}}),
]
