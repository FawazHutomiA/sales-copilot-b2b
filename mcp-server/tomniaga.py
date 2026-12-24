"""Klien API Tom Niaga untuk server MCP. Hanya butuh httpx, jadi bisa dites tanpa paket mcp.

Semua aturan (peran, isolasi perusahaan, harga, batas diskon, SQL read-only) ditegakkan oleh API
Tom Niaga. Modul ini hanya memanggil API dengan kunci pengguna dan merapikan jawabannya supaya
ringkas untuk model.
"""

import os

import httpx

DEFAULT_URL = "https://tom-niaga.vercel.app"
QUOTE_STATUSES = ("draft", "pending_approval", "approved", "rejected", "sent", "expired")


class ApiError(Exception):
    """Pesan dari API yang aman ditampilkan ke model dan pengguna."""


class TomNiaga:
    def __init__(self, key: str | None = None, base_url: str | None = None, client: httpx.Client | None = None):
        if client is None:
            key = key or os.getenv("TOM_NIAGA_API_KEY", "")
            if not key.startswith("tn_"):
                raise ApiError("TOM_NIAGA_API_KEY belum diisi. Buat kunci di Tom Niaga: menu Akses MCP.")
            client = httpx.Client(
                base_url=(base_url or os.getenv("TOM_NIAGA_URL") or DEFAULT_URL).rstrip("/"),
                headers={"Authorization": f"Bearer {key}", "User-Agent": "tom-niaga-mcp"},
                timeout=30,
            )
        self.http = client

    # ------------------------------------------------------------ HTTP

    def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ApiError(f"Tidak bisa menghubungi Tom Niaga ({type(error).__name__})") from error
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            raise ApiError(body.get("detail") or f"Tom Niaga menolak permintaan (HTTP {response.status_code})")
        return body

    # ------------------------------------------------------------ tool

    def profile(self) -> dict:
        me = self._call("GET", "/api/me")
        return {"nama": me["name"], "peran": me["role"], "perusahaan": me["tenant"]["name"],
                "wewenang": me["permissions"]}

    def products(self, query: str = "", limit: int = 20) -> dict:
        rows = self._call("GET", "/api/products", params={"q": query})["products"]
        items = [{"id": p["id"], "sku": p["sku"], "nama": p["name"], "kategori": p["category"],
                  "satuan": p["unit"], "isi": p["unit_content"], "harga_dasar": p["base_price"], "stok": p["stock"]}
                 for p in rows if p.get("active", True)]
        return {"produk": items[:limit], "total_cocok": len(items)}

    def customers(self, query: str = "", limit: int = 20) -> dict:
        rows = self._call("GET", "/api/customers", params={"q": query})["customers"]
        items = [{"id": c["id"], "nama": c["name"], "jenis": c["type"], "kota": c["city"], "wilayah": c["region"],
                  "sales": c["sales_name"]} for c in rows]
        return {"pelanggan": items[:limit], "total_cocok": len(items)}

    @staticmethod
    def _lines(lines: list[dict]) -> list[dict]:
        try:
            return [{"product_id": int(l["produk_id"]), "qty": int(l["jumlah"]),
                     "discount_pct": float(l.get("diskon_persen") or 0)} for l in lines]
        except (KeyError, TypeError, ValueError) as error:
            raise ApiError("Setiap baris butuh produk_id dan jumlah (bilangan bulat), diskon_persen opsional") from error

    @staticmethod
    def _priced_lines(lines: list[dict]) -> list[dict]:
        return [{"produk": l.get("name"), "sku": l.get("sku"), "jumlah": l.get("qty"), "tingkat": l.get("tier_name"),
                 "diskon_tambahan_persen": l.get("extra_discount_pct"), "harga_satuan": l.get("unit_price"),
                 "subtotal": l.get("line_total"), "status": l.get("status"), "alasan": l.get("reason") or ""}
                for l in lines]

    def preview(self, customer_id: int, lines: list[dict]) -> dict:
        result = self._call("POST", "/api/quotes/preview",
                            json={"customer_id": int(customer_id), "lines": self._lines(lines)})
        summary = result["summary"]
        return {
            "pelanggan": result["customer"]["name"],
            "baris": self._priced_lines(result["lines"]),
            "total": summary["total"],
            "status": summary["status"],  # ok / approval / rejected
            "perlu_persetujuan_manajer": result.get("needs_approval", summary["status"] == "approval"),
            "catatan": "Harga dihitung server Tom Niaga. Baris berstatus rejected membuat draf tidak bisa disimpan.",
        }

    def create_draft(self, customer_id: int, lines: list[dict], note: str = "", base_url: str = "") -> dict:
        quote = self._call("POST", "/api/quotes",
                           json={"customer_id": int(customer_id), "lines": self._lines(lines), "note": note or None})
        return {**self._quote(quote), "baris": self._priced_lines(quote["lines"]),
                "langkah_berikutnya": "Draf tersimpan. Pengajuan dan persetujuan dilakukan di aplikasi Tom Niaga.",
                "link": f"{(base_url or str(self.http.base_url)).rstrip('/')}/penawaran/{quote['id']}"}

    @staticmethod
    def _quote(q: dict) -> dict:
        return {"id": q["id"], "nomor": q["number"], "status": q["status"], "pelanggan": q["customer"]["name"],
                "sales": q["sales"]["name"], "total": q["total"], "perlu_persetujuan": q["needs_approval"],
                "berlaku_sampai": q["valid_until"], "dibuat": q["created_at"]}

    def quotes(self, status: str | None = None, limit: int = 20) -> dict:
        if status and status not in QUOTE_STATUSES:
            raise ApiError(f"Status harus salah satu dari: {', '.join(QUOTE_STATUSES)}")
        rows = [q for q in self._call("GET", "/api/quotes")["quotes"] if not status or q["status"] == status]
        return {"penawaran": [self._quote(q) for q in rows[:limit]], "total_cocok": len(rows)}

    def quote(self, quote_id: int) -> dict:
        q = self._call("GET", f"/api/quotes/{int(quote_id)}")
        return {**self._quote(q), "baris": self._priced_lines(q["lines"]), "catatan": q.get("note", ""),
                "riwayat": [{"langkah": h["action"], "oleh": h["user"], "waktu": h["at"], "catatan": h["note"]}
                            for h in q.get("history", [])]}

    def dashboard(self) -> dict:
        return self._call("GET", "/api/analytics/dashboard")

    def schema(self) -> dict:
        return self._call("GET", "/api/analytics/schema")

    def sql(self, sql: str) -> dict:
        result = self._call("POST", "/api/analytics/sql", json={"sql": sql})
        if "error" in result:  # ditolak validator atau database: dikembalikan supaya model bisa memperbaiki
            return {"error": result["error"], "sql": result.get("sql")}
        rows = result["rows"]
        return {"kolom": result["columns"], "baris": rows[:200], "jumlah_baris": len(rows),
                "terpotong": len(rows) > 200, "sql_dijalankan": result["sql"]}
