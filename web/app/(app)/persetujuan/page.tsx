"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";
import { api, formatDate, formatPct, rupiah, type ApprovalItem } from "@/lib/api";
import { Skeleton } from "@/components/Loading";

const ago = (iso: string) => {
  const hours = Math.floor((Date.now() - new Date(iso).getTime()) / 3_600_000);
  if (hours < 1) return "baru saja";
  if (hours < 24) return `${hours} jam lalu`;
  return `${Math.floor(hours / 24)} hari lalu`;
};

/** Antrian persetujuan diskon: semua bahan keputusan dalam satu kartu. */
export default function ApprovalsPage() {
  const me = useMe();
  const [items, setItems] = useState<ApprovalItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ quotes: ApprovalItem[] }>("/api/approvals").then((d) => setItems(d.quotes)).catch((e) => setError((e as Error).message));
  }, []);

  if (!me.permissions.includes("approve")) return <Alert>Halaman ini untuk manajer dan owner.</Alert>;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Persetujuan</h1>
        <p className="mt-1 text-sm text-slate-500">Penawaran dengan diskon di atas batas sales. Yang paling lama menunggu ada di atas.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      {!items && !error && (
        <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      )}
      {items?.length === 0 && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
          <p className="font-medium">Tidak ada yang menunggu persetujuan</p>
          <p className="mt-1 text-sm text-slate-500">Pengajuan baru dari sales akan muncul di sini.</p>
        </div>
      )}
      <ul className="space-y-3">
        {items?.map((q) => (
          <li key={q.id}>
            <Link href={`/penawaran/${q.id}`}
              className="block rounded-2xl border border-slate-200 bg-white p-5 transition hover:border-brand-600/40 hover:shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="flex items-center gap-2">
                    <span className="font-mono text-xs font-medium text-brand-700">{q.number}</span>
                    <span className="text-xs text-slate-400">· {q.submitted_at ? ago(q.submitted_at) : ""}</span>
                  </p>
                  <p className="mt-0.5 text-base font-semibold">{q.customer.name}</p>
                  <p className="text-sm text-slate-500">{q.sales.name} · {q.line_count} produk{q.customer.city && ` · ${q.customer.city}`}</p>
                </div>
                <div className="text-right">
                  <p className="text-lg font-semibold tabular-nums">{rupiah(q.total)}</p>
                  <p className="text-xs text-slate-500">diskon tertinggi {formatPct(q.max_discount_pct)}%</p>
                </div>
              </div>
              {q.submit_note && (
                <p className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">“{q.submit_note}”</p>
              )}
              <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                <Fact label="Margin" value={q.margin_pct != null ? `${formatPct(q.margin_pct)}%` : "–"} />
                <Fact label="Potongan" value={rupiah(q.discount_total)} />
                <Fact label="Belanja 12 bulan" value={q.customer_history.invoices ? `${rupiah(q.customer_history.total)} · ${q.customer_history.invoices} faktur` : "Belum ada"} />
                <Fact label="Faktur terakhir" value={q.customer_history.last_invoice ? formatDate(q.customer_history.last_invoice) : "–"} />
              </dl>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  );
}
