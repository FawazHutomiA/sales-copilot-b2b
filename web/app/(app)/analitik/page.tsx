"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BarList, LineChart, Meter, rupiahShort } from "@/components/Charts";
import { Skeleton } from "@/components/Loading";
import { Alert, BUTTON } from "@/components/ui";
import { api, formatNumber, rupiah, type Dashboard } from "@/lib/api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const monthShort = (iso: string) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(2, 4)}`;
const monthLong = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("id-ID", { month: "long", year: "numeric" });

/** Dashboard tanpa LLM: angka tetap dari view analitik, bulan acuan = bulan terakhir yang punya faktur. */
export default function DashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Dashboard>("/api/analytics/dashboard").then(setData).catch((e) => setError((e as Error).message));
  }, []);

  if (error) return <Alert>{error}</Alert>;
  if (!data) return <DashboardSkeleton />;
  if (!data.month || !data.kpi) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
        <p className="font-medium">Belum ada data penjualan</p>
        <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
          Import faktur penjualan (dan target sales jika ada) dari CSV. Dashboard dan Tanya data memakai data itu.
        </p>
        <Link href="/analitik/data" className={`${BUTTON} mt-5`}>Import data penjualan</Link>
      </div>
    );
  }

  const k = data.kpi;
  const change = k.revenue_previous ? ((k.revenue - k.revenue_previous) / k.revenue_previous) * 100 : null;
  const pending = data.pipeline.pending_approval;
  return (
    <div className="space-y-5">
      <p className="text-sm text-slate-500">Bulan acuan: <b className="font-medium text-ink">{monthLong(data.month)}</b> (bulan terakhir yang punya faktur).</p>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Penjualan" value={rupiahShort(k.revenue)}
          delta={change === null ? undefined : `${change >= 0 ? "+" : "−"}${Math.abs(change).toFixed(1).replace(".", ",")}% dari bulan sebelumnya`}
          good={change === null ? undefined : change >= 0} />
        <Stat label="Margin" value={k.margin_pct === null ? "–" : `${String(k.margin_pct).replace(".", ",")}%`} delta={`${formatNumber(k.invoices)} faktur`} />
        <Stat label="Capaian target" value={k.target_pct === null ? "–" : `${String(k.target_pct).replace(".", ",")}%`}
          delta={k.target ? `dari ${rupiahShort(k.target)}` : "Target belum diimport"} good={k.target_pct === null ? undefined : k.target_pct >= 100} />
        <Link href="/persetujuan" className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-brand-600/40">
          <p className="text-sm text-slate-500">Menunggu persetujuan</p>
          <p className="mt-1 text-2xl font-semibold">{pending?.count ?? 0}</p>
          <p className="mt-0.5 text-xs text-slate-500">{pending ? `${rupiahShort(pending.total)} penawaran` : "Tidak ada antrian"}</p>
        </Link>
      </div>

      <Card title="Penjualan per bulan" note="12 bulan sampai bulan acuan">
        <LineChart label="Penjualan per bulan" points={(data.monthly ?? []).map((m) => ({ label: monthShort(m.month), value: m.revenue }))} />
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Penjualan per wilayah" note={monthLong(data.month)}>
          {data.regions?.length
            ? <BarList label="Penjualan per wilayah" bars={data.regions.map((r) => ({ label: r.region, value: r.revenue, hint: rupiah(r.revenue) }))} />
            : <Empty />}
        </Card>
        <Card title="Produk terlaris" note="3 bulan terakhir, menurut penjualan">
          {data.top_products?.length
            ? <BarList label="Produk terlaris" bars={data.top_products.map((p) => ({ label: p.name, value: p.revenue, hint: `${formatNumber(p.qty)} ${p.unit} · ${p.category}` }))} />
            : <Empty />}
        </Card>
      </div>

      <Card title="Sales dan target" note={monthLong(data.month)}>
        {data.sales?.length ? (
          <ul className="divide-y divide-slate-100">
            {data.sales.map((s) => {
              const pct = s.target ? (s.actual / s.target) * 100 : null;
              return (
                <li key={s.name} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-4 py-2.5 text-sm">
                  <span className="truncate font-medium">{s.name}</span>
                  {s.target ? <Meter value={s.actual} target={s.target} /> : <span className="text-xs text-slate-400">tanpa target</span>}
                  <span className="text-right text-xs tabular-nums text-slate-600">
                    <b className="font-semibold text-ink">{rupiahShort(s.actual)}</b>
                    {s.target ? ` / ${rupiahShort(s.target)} · ${Math.round(pct!)}%` : ""}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : <Empty />}
      </Card>
    </div>
  );
}

function Stat({ label, value, delta, good }: { label: string; value: string; delta?: string; good?: boolean }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      {delta && (
        <p className={`mt-0.5 text-xs ${good === undefined ? "text-slate-500" : good ? "text-brand-700" : "text-red-600"}`}>
          {good !== undefined && <span aria-hidden>{good ? "▲ " : "▼ "}</span>}{delta}
        </p>
      )}
    </div>
  );
}

function Card({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="mb-4 flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-semibold">{title}</h2>
        {note && <span className="text-xs text-slate-500">{note}</span>}
      </div>
      {children}
    </section>
  );
}

function Empty() {
  return <p className="py-6 text-center text-sm text-slate-400">Belum ada data.</p>;
}

function DashboardSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-label="Memuat dashboard">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24 rounded-2xl" />)}</div>
      <Skeleton className="h-64 rounded-2xl" />
      <div className="grid gap-5 lg:grid-cols-2"><Skeleton className="h-48 rounded-2xl" /><Skeleton className="h-48 rounded-2xl" /></div>
    </div>
  );
}
