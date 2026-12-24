"use client";

import { useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/Session";
import { Alert, BUTTON, BUTTON_GHOST, Field, INPUT } from "@/components/ui";
import { useFieldErrors } from "@/components/FormErrors";
import { api, formatDate } from "@/lib/api";
import { TableSkeleton, Busy } from "@/components/Loading";

type ApiKey = { id: string; name: string; prefix: string; created_at: string; last_used_at: string | null; revoked_at: string | null };

const TOOLS = [
  ["profil_saya", "Pemilik kunci, peran, dan perusahaan"],
  ["cari_produk, cari_pelanggan", "Katalog dan pelanggan (sales: pelanggannya sendiri)"],
  ["hitung_penawaran", "Harga, tingkat, dan batas diskon dihitung server"],
  ["buat_draf_penawaran", "Menyimpan draf saja; pengajuan dan persetujuan tetap di aplikasi"],
  ["daftar_penawaran, lihat_penawaran", "Status, baris, dan riwayat penawaran"],
  ["ringkasan_penjualan, skema_data, jalankan_sql", "Analitik read-only (owner dan manajer)"],
];

function config(key: string, origin: string) {
  return JSON.stringify({
    mcpServers: {
      "tom-niaga": {
        command: "/path/ke/sales-copilot-b2b/mcp-server/.venv/bin/python",
        args: ["/path/ke/sales-copilot-b2b/mcp-server/server.py"],
        env: { TOM_NIAGA_API_KEY: key, TOM_NIAGA_URL: origin },
      },
    },
  }, null, 2);
}

export default function McpAccessPage() {
  const me = useMe();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("Claude Desktop");
  const [created, setCreated] = useState<{ key: string; name: string } | null>(null);
  const [copied, setCopied] = useState("");
  const [busy, setBusy] = useState("");
  const [confirming, setConfirming] = useState("");
  const { errors, validate, clear } = useFieldErrors();

  const load = useCallback(() => {
    api<{ keys: ApiKey[] }>("/api/keys").then((d) => setKeys(d.keys)).catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!validate(e.currentTarget)) return;
    setError("");
    setBusy("create");
    try {
      const data = await api<ApiKey & { key: string }>("/api/keys", "POST", { name });
      setCreated({ key: data.key, name: data.name });
      setCopied("");
      load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function revoke(key: ApiKey) {
    setError("");
    setBusy(key.id);
    try {
      await api(`/api/keys/${key.id}`, "DELETE");
      setConfirming("");
      if (created && key.prefix && created.key.startsWith(key.prefix)) setCreated(null);
      load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function copy(text: string, what: string) {
    await navigator.clipboard.writeText(text).catch(() => null);
    setCopied(what);
  }

  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const active = keys?.filter((k) => !k.revoked_at).length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Akses MCP</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">
          Hubungkan Claude Desktop atau klien MCP lain ke data {me.tenant.name}. Kunci mewarisi peran Anda, tetapi hanya bisa
          membaca data dan membuat draf penawaran: tidak bisa mengajukan, menyetujui, mengubah aturan, atau melihat harga pokok.
        </p>
      </div>
      {error && <Alert>{error}</Alert>}

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold">Buat kunci</h2>
        <form noValidate onSubmit={create} className="mt-4 flex flex-wrap items-start gap-3">
          <div className="w-full max-w-xs">
            <Field label="Nama kunci" name="name" required maxLength={60} value={name} error={errors.name}
              placeholder="mis. Claude Desktop di laptop" onChange={(e) => { setName(e.target.value); clear("name"); }} />
          </div>
          <button type="submit" disabled={busy === "create"} className={`${BUTTON} sm:mt-7`}>
            {busy === "create" ? <Busy>Membuat…</Busy> : "Buat kunci"}
          </button>
        </form>
        {created && (
          <div className="mt-4 space-y-3 rounded-xl bg-brand-50 p-3">
            <p className="text-sm text-brand-800">
              Kunci <b>{created.name}</b>. Salin sekarang: kunci ini <b>hanya ditampilkan sekali</b>. Simpan seperti password.
            </p>
            <div className="flex gap-2">
              <input readOnly value={created.key} className={`${INPUT} font-mono text-xs`} onFocus={(e) => e.target.select()} aria-label="Kunci API" />
              <button onClick={() => copy(created.key, "key")} className={BUTTON_GHOST}>{copied === "key" ? "Tersalin" : "Salin"}</button>
            </div>
            <p className="text-sm text-brand-800">
              Tambahkan ke <code className="rounded bg-white px-1">claude_desktop_config.json</code> (ganti <code className="rounded bg-white px-1">/path/ke</code> dengan lokasi repo), lalu mulai ulang Claude Desktop:
            </p>
            <div className="relative">
              <pre className="overflow-x-auto rounded-lg bg-white p-3 text-xs">{config(created.key, origin)}</pre>
              <button onClick={() => copy(config(created.key, origin), "config")} className={`${BUTTON_GHOST} absolute right-2 top-2`}>
                {copied === "config" ? "Tersalin" : "Salin"}
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between px-4 py-3">
          <h2 className="font-semibold">Kunci saya</h2>
          <span className="text-xs text-slate-500">{active} dari 5 aktif</span>
        </div>
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3 font-medium">Nama</th>
              <th className="hidden px-4 py-3 font-medium sm:table-cell">Dibuat</th>
              <th className="px-4 py-3 font-medium">Terakhir dipakai</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {!keys && <TableSkeleton cols={4} />}
            {keys?.length === 0 && (
              <tr className="border-t border-slate-100"><td colSpan={4} className="px-4 py-6 text-center text-slate-500">Belum ada kunci.</td></tr>
            )}
            {keys?.map((k) => (
              <tr key={k.id} className={`border-t border-slate-100 ${k.revoked_at ? "text-slate-400" : ""}`}>
                <td className="px-4 py-3">
                  <p className="font-medium">{k.name}</p>
                  <p className="font-mono text-xs text-slate-500">{k.prefix}…</p>
                </td>
                <td className="hidden px-4 py-3 sm:table-cell">{formatDate(k.created_at)}</td>
                <td className="px-4 py-3">{k.last_used_at ? formatDate(k.last_used_at) : "Belum pernah"}</td>
                <td className="px-4 py-3 text-right">
                  {k.revoked_at ? (
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500">Dicabut</span>
                  ) : confirming === k.id ? (
                    <span className="inline-flex flex-wrap justify-end gap-2">
                      <button onClick={() => revoke(k)} disabled={busy === k.id} className={`${BUTTON} bg-red-600! hover:bg-red-700!`}>
                        {busy === k.id ? <Busy>Mencabut…</Busy> : "Ya, cabut"}
                      </button>
                      <button onClick={() => setConfirming("")} className={BUTTON_GHOST}>Batal</button>
                    </span>
                  ) : (
                    <button onClick={() => setConfirming(k.id)} className={BUTTON_GHOST}>Cabut</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold">Tool yang tersedia</h2>
        <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[minmax(0,18rem)_1fr]">
          {TOOLS.map(([tool, desc]) => (
            <div key={tool} className="contents">
              <dt className="font-mono text-xs text-slate-700 sm:pt-0.5">{tool}</dt>
              <dd className="text-slate-500">{desc}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-slate-500">Batas 600 permintaan per jam per kunci. Kunci berhenti berlaku jika dicabut atau akun dinonaktifkan.</p>
      </section>
    </div>
  );
}
