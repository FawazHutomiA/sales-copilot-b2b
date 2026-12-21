"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CheckBadge, StatusBadge } from "@/components/QuoteBits";
import { useMe } from "@/components/Session";
import { Alert, BUTTON } from "@/components/ui";
import { api, formatDate, rupiah, type QuoteSummary } from "@/lib/api";
import { TableSkeleton } from "@/components/Loading";

export default function QuotesPage() {
  const me = useMe();
  const [quotes, setQuotes] = useState<QuoteSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ quotes: QuoteSummary[] }>("/api/quotes").then((d) => setQuotes(d.quotes)).catch((e) => setError((e as Error).message));
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Penawaran</h1>
          <p className="mt-1 text-sm text-slate-500">
            {me.role === "sales" ? "Penawaran yang Anda buat." : `Semua penawaran ${me.tenant.name}.`}
          </p>
        </div>
        <Link href="/penawaran/baru" className={BUTTON}>Buat penawaran</Link>
      </div>
      {error && <Alert>{error}</Alert>}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Nomor</th>
                <th className="px-4 py-3 font-medium">Pelanggan</th>
                {me.role !== "sales" && <th className="px-4 py-3 font-medium">Sales</th>}
                <th className="px-4 py-3 font-medium">Dibuat</th>
                <th className="px-4 py-3 text-right font-medium">Total</th>
                <th className="px-4 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {!quotes && <TableSkeleton cols={me.role === "sales" ? 5 : 6} />}
              {quotes?.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-500">Belum ada penawaran.</td></tr>
              )}
              {quotes?.map((q) => (
                <tr key={q.id} className="border-t border-slate-100 hover:bg-slate-50/60">
                  <td className="px-4 py-2.5"><Link href={`/penawaran/${q.id}`} className="font-mono text-xs font-medium text-brand-700 hover:underline">{q.number}</Link></td>
                  <td className="px-4 py-2.5 font-medium">{q.customer.name}</td>
                  {me.role !== "sales" && <td className="px-4 py-2.5 text-slate-600">{q.sales.name}</td>}
                  <td className="px-4 py-2.5 text-slate-600">{formatDate(q.created_at)}</td>
                  <td className="px-4 py-2.5 text-right font-medium tabular-nums">{rupiah(q.total)}</td>
                  <td className="space-x-2 px-4 py-2.5">
                    <StatusBadge status={q.status} />
                    {q.needs_approval && q.status === "draft" && <CheckBadge status="approval" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
