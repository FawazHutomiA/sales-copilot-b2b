"use client";

import { useEffect, useState, type ReactNode } from "react";
import { LineChart } from "@/components/Charts";
import { Busy, Skeleton } from "@/components/Loading";
import { useReloadMe } from "@/components/Session";
import { Alert, BUTTON, BUTTON_GHOST } from "@/components/ui";
import { api, formatDate, formatNumber, ROLE_LABEL, type Usage, type UsageRow } from "@/lib/api";

const FEATURE_LABEL = { quote_agent: "Asisten penawaran", analytics: "Tanya data" };

const usdFormat = new Intl.NumberFormat("id-ID", { style: "currency", currency: "USD", currencyDisplay: "code", minimumFractionDigits: 2, maximumFractionDigits: 4 });
const usd = (value: number) => (value > 0 && value < 0.0001 ? "< USD 0,0001" : usdFormat.format(value));
const monthLong = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("id-ID", { month: "long", year: "numeric" });

/** Paket (simulasi), kuota bulan berjalan, dan biaya LLM. Hanya owner. */
export default function UsagePage() {
  const reloadMe = useReloadMe();
  const [data, setData] = useState<Usage | null>(null);
  const [error, setError] = useState("");
  const [planError, setPlanError] = useState("");
  const [confirming, setConfirming] = useState<Usage["plan"] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Usage>("/api/usage").then(setData).catch((e) => setError((e as Error).message));
  }, []);

  async function changePlan(plan: Usage["plan"]) {
    if (confirming !== plan) return setConfirming(plan);
    setBusy(true);
    setPlanError("");
    try {
      setData(await api<Usage>("/api/plan", "PUT", { plan }));
      reloadMe();
    } catch (e) {
      setPlanError((e as Error).message);
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  }

  if (error) return <Alert>{error}</Alert>;
  if (!data) {
    return (
      <div className="space-y-5" role="status" aria-label="Memuat pemakaian">
        <Skeleton className="h-48 rounded-2xl" />
        <Skeleton className="h-64 rounded-2xl" />
      </div>
    );
  }

  const { totals, messages, members } = data;
  const perMessage = messages.used ? totals.cost_usd / messages.used : null;
  return (
    <div className="space-y-5">
      <Card title="Paket" note="Simulasi: ganti paket langsung berlaku tanpa pembayaran.">
        <div className="grid gap-3 md:grid-cols-2">
          {data.plans.map((p) => {
            const active = p.key === data.plan;
            return (
              <div key={p.key} className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 ${active ? "border-brand-600 bg-brand-50/60" : "border-slate-200"}`}>
                <div>
                  <p className="font-semibold">{p.name}</p>
                  <p className="mt-0.5 text-sm text-slate-600">{formatNumber(p.messages)} pesan per bulan, {p.members} anggota aktif</p>
                </div>
                {active ? (
                  <span className="rounded-full bg-brand-100 px-2.5 py-1 text-xs font-medium text-brand-800">Paket Anda</span>
                ) : (
                  <div className="flex gap-2">
                    {confirming === p.key && !busy && <button onClick={() => setConfirming(null)} className={BUTTON_GHOST}>Batal</button>}
                    <button onClick={() => changePlan(p.key)} disabled={busy} className={p.key === "pro" ? BUTTON : BUTTON_GHOST}>
                      {busy ? <Busy>Mengganti…</Busy> : confirming === p.key ? `Ya, pakai ${p.name}` : `Ganti ke ${p.name}`}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {planError && <div className="mt-3"><Alert>{planError}</Alert></div>}
        <div className="mt-5 grid gap-5 md:grid-cols-2">
          <Limit label="Pesan bulan ini" {...messages} note={`Terisi lagi ${formatDate(data.resets_on)}. Pesan yang gagal dijawab tidak dihitung.`} />
          <Limit label="Anggota aktif" {...members} note="Termasuk owner. Anggota nonaktif tidak dihitung." />
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Perkiraan biaya AI" value={usd(totals.cost_usd)} note={perMessage === null ? monthLong(data.month) : `${usd(perMessage)} per pesan`} />
        <Stat label="Token input" value={formatNumber(totals.input_tokens)} note="Instruksi, riwayat, dan data" />
        <Stat label="Token output" value={formatNumber(totals.output_tokens)} note="Termasuk token berpikir" />
        <Stat label="Panggilan model" value={formatNumber(totals.calls)}
          note={totals.calls ? `${(totals.avg_latency_ms / 1000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} detik rata-rata, ${formatNumber(totals.failed_calls)} gagal` : "Belum ada"} />
      </div>
      <p className="text-xs text-slate-500">Biaya dihitung dari harga berbayar resmi Gemini saat pesan dikirim. Selama memakai kuota gratis Google, tidak ada tagihan sebenarnya.</p>

      <Card title="Pesan per hari" note={monthLong(data.month)}>
        <LineChart whole label="Pesan per hari" height={180} format={formatNumber}
          points={data.daily.map((d) => ({ label: `${Number(d.date.slice(8))}`, value: d.messages }))} />
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Per fitur" note="Bulan ini">
          <UsageTable head="Fitur" rows={data.features.map((f) => ({ ...f, label: FEATURE_LABEL[f.key] }))} />
        </Card>
        <Card title="Per anggota" note="Bulan ini">
          <UsageTable head="Nama" rows={data.users.map((u) => ({ ...u, label: u.name, hint: ROLE_LABEL[u.role] }))} />
        </Card>
      </div>
      <Card title="Riwayat bulanan" note="6 bulan terakhir">
        <UsageTable head="Bulan" rows={data.months.map((m) => ({ ...m, label: monthLong(m.key) }))} />
      </Card>
    </div>
  );
}

function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-2xl border border-slate-200 bg-white p-5">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="font-semibold">{title}</h2>
        {note && <span className="text-xs text-slate-500">{note}</span>}
      </div>
      {children}
    </section>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      <p className="mt-0.5 text-xs text-slate-500">{note}</p>
    </div>
  );
}

/** Pemakaian terhadap batas: makin penuh makin memperingatkan. */
function Limit({ label, used, limit, note }: { label: string; used: number; limit: number; note: string }) {
  const pct = (used / limit) * 100;
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between text-sm">
        <span className="font-medium">{label}</span>
        <span className="tabular-nums text-slate-600"><b className="font-semibold text-ink">{formatNumber(used)}</b> dari {formatNumber(limit)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="meter" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={limit}>
        <div className={`h-full rounded-full ${pct >= 100 ? "bg-red-600" : pct >= 80 ? "bg-amber-600" : "bg-brand-600"}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <p className="mt-1.5 text-xs text-slate-500">{note}</p>
    </div>
  );
}

function UsageTable({ head, rows }: { head: string; rows: (UsageRow & { label: string; hint?: string })[] }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-slate-500">Belum ada pemakaian.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate-500">
          <tr>
            <th className="pb-2 font-medium">{head}</th>
            <th className="pb-2 pl-4 text-right font-medium">Pesan</th>
            <th className="pb-2 pl-4 text-right font-medium">Token</th>
            <th className="pb-2 pl-4 text-right font-medium">Biaya</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-slate-100">
              <td className="py-2">{r.label}{r.hint && <span className="ml-1.5 text-xs text-slate-500">{r.hint}</span>}</td>
              <td className="py-2 pl-4 text-right tabular-nums">{formatNumber(r.messages)}</td>
              <td className="py-2 pl-4 text-right tabular-nums">{formatNumber(r.input_tokens + r.output_tokens)}</td>
              <td className="whitespace-nowrap py-2 pl-4 text-right tabular-nums">{usd(r.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
