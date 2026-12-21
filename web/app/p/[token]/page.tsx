"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { BUTTON, BUTTON_GHOST } from "@/components/ui";
import { PageSkeleton } from "@/components/Loading";
import { api, formatDate, formatNumber, formatPct, rupiah, type PublicQuote } from "@/lib/api";

/** Penawaran untuk pelanggan, dibuka dari link tanpa login. */
export default function PublicQuotePage() {
  const { token } = useParams<{ token: string }>();
  const [quote, setQuote] = useState<PublicQuote | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    api<PublicQuote>(`/api/public/quotes/${encodeURIComponent(token)}`).then(setQuote).catch(() => setMissing(true));
  }, [token]);

  if (missing) {
    return (
      <main className="grid min-h-screen place-items-center px-4">
        <div className="text-center">
          <p className="text-lg font-semibold">Penawaran tidak ditemukan</p>
          <p className="mt-1 text-sm text-slate-500">Link mungkin salah atau sudah tidak berlaku. Hubungi sales Anda.</p>
        </div>
      </main>
    );
  }
  if (!quote) return <main className="mx-auto max-w-3xl px-4 py-10"><PageSkeleton /></main>;

  const q = quote;
  const pdf = `/api/public/quotes/${encodeURIComponent(token)}/pdf`;
  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:py-12">
      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="h-1.5 bg-brand-700" />
        <div className="flex flex-wrap items-start justify-between gap-4 p-6 sm:p-8">
          <div>
            <p className="text-lg font-semibold">{q.company}</p>
            <p className="text-sm text-slate-500">Penawaran harga untuk {q.customer.name}{q.customer.city && `, ${q.customer.city}`}</p>
          </div>
          <div className="sm:text-right">
            <p className="font-mono text-sm font-semibold">{q.number}</p>
            <p className="text-xs text-slate-500">{q.approved_at && `${formatDate(q.approved_at)} · `}berlaku sampai {formatDate(q.valid_until)}</p>
          </div>
        </div>

        {q.status === "expired" && (
          <p className="mx-6 mb-4 rounded-xl bg-red-50 px-4 py-2.5 text-sm text-red-700 sm:mx-8">
            Penawaran ini sudah melewati masa berlaku. Hubungi sales untuk harga terbaru.
          </p>
        )}

        <ul className="divide-y divide-slate-100 border-y border-slate-100">
          {q.lines.map((l, i) => {
            const discount = [l.tier_discount_pct > 0 && `${formatPct(l.tier_discount_pct)}%`, l.extra_discount_pct > 0 && `+${formatPct(l.extra_discount_pct)}%`]
              .filter(Boolean).join(" ");
            return (
              <li key={i} className="flex items-start justify-between gap-4 px-6 py-3.5 sm:px-8">
                <div className="min-w-0">
                  <p className="font-medium">{l.name}</p>
                  <p className="text-xs text-slate-500">
                    {formatNumber(l.qty)} {l.unit}{l.unit_content && ` · ${l.unit_content}`} × {rupiah(l.unit_price)}
                    {discount && <> · <span className="line-through">{rupiah(l.base_price)}</span> diskon {discount}</>}
                  </p>
                </div>
                <p className="shrink-0 font-semibold tabular-nums">{rupiah(l.line_total)}</p>
              </li>
            );
          })}
        </ul>

        <dl className="ml-auto max-w-xs space-y-1 p-6 text-sm sm:px-8">
          <div className="flex justify-between"><dt className="text-slate-500">Harga dasar</dt><dd className="tabular-nums">{rupiah(q.gross_total)}</dd></div>
          <div className="flex justify-between"><dt className="text-slate-500">Potongan</dt><dd className="tabular-nums">−{rupiah(q.discount_total)}</dd></div>
          <div className="flex justify-between pt-1 text-lg font-semibold"><dt>Total</dt><dd className="text-brand-700 tabular-nums">{rupiah(q.total)}</dd></div>
          <p className="text-right text-xs text-slate-400">Belum termasuk PPN dan ongkos kirim.</p>
        </dl>

        {q.note && (
          <div className="border-t border-slate-100 px-6 py-4 text-sm sm:px-8">
            <p className="font-medium">Catatan</p>
            <p className="mt-1 whitespace-pre-line text-slate-600">{q.note}</p>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50 px-6 py-4 sm:px-8">
          <p className="text-sm text-slate-600">Pertanyaan? Hubungi {q.sales.name} · <a href={`mailto:${q.sales.email}`} className="text-brand-700 hover:underline">{q.sales.email}</a></p>
          <div className="flex gap-2">
            <a href={pdf} target="_blank" rel="noopener" className={BUTTON_GHOST}>Lihat PDF</a>
            <a href={`${pdf}?download=1`} className={BUTTON}>Unduh PDF</a>
          </div>
        </div>
      </div>
      <p className="mt-4 text-center text-xs text-slate-400">Dibuat dengan Tom Niaga · aplikasi portofolio, data simulasi</p>
    </main>
  );
}
