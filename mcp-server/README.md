# Server MCP Tom Niaga

Server MCP (stdio) agar Claude Desktop atau klien MCP lain bisa membaca data Tom Niaga dan membuat
draf penawaran. Server ini hanya memanggil API Tom Niaga dengan kunci API pengguna; semua aturan
(peran, isolasi perusahaan, harga, batas diskon, SQL read-only) ditegakkan oleh API.

1. Buat kunci di Tom Niaga, menu **Akses MCP**. Kunci hanya ditampilkan sekali.
2. Pasang dependensi:

   ```bash
   python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt
   ```

3. Tambahkan ke `claude_desktop_config.json`, lalu mulai ulang Claude Desktop:

   ```json
   {
     "mcpServers": {
       "tom-niaga": {
         "command": "/path/ke/sales-copilot-b2b/mcp-server/.venv/bin/python",
         "args": ["/path/ke/sales-copilot-b2b/mcp-server/server.py"],
         "env": { "TOM_NIAGA_API_KEY": "tn_...", "TOM_NIAGA_URL": "https://tom-niaga.vercel.app" }
       }
     }
   }
   ```

| File | Isi |
|---|---|
| `server.py` | Definisi 10 tool (FastMCP) |
| `tomniaga.py` | Klien API dan perapian jawaban; hanya butuh httpx, dites di `api/test_mcp.py` |

Contoh pertanyaan di Claude: "Berapa penjualan per wilayah November 2026?", "Hitung penawaran 60 dus
mie goreng untuk Kafe Mandiri dengan diskon 8%", "Simpan sebagai draf".
