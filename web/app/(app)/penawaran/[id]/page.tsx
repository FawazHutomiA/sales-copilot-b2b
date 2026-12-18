"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckBadge, StatusBadge } from "@/components/QuoteBits";
import { useMe } from "@/components/Session";
import { Alert, BUTTON, BUTTON_GHOST } from "@/components/ui";
import { api, formatDate, formatNumber, formatPct, rupiah, type Quote } from "@/lib/api";
import { Busy, PageSkeleton } from "@/components/Loading";

export default function QuotePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const me = useMe();
  const showCost = me.permissions.includes("manage_catalog");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Quote>(`/api/quotes/${encodeURIComponent(id)}`).then(setQuote).catch((e) => setError((e as Error).message));
  }, [id]);

  async function remove() {
    setBusy(true);
    try {
      await api(`/api/quotes/${quote!.id}`, "DELETE");
      router.replace("/penawaran");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  if (!quote) return error ? <Alert>{error}</Alert> : <PageSkeleton />;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href="/penawaran" className="text-sm text-slate-500 hover:text-ink">← Penawaran</Link>
          <h1 className="mt-1 flex items-center gap-3 text-2xl font-semibold">
            <span className="font-mono">{quote.number}</span> <StatusBadge status={quote.status} />
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            {quote.customer.name}{quote.customer.city && ` · ${quote.customer.city}`} · dibuat {formatDate(quote.created_at)} oleh {quote.sales.name} · berlaku sampai {formatDate(quote.valid_until)}
          </p>
        </div>
        {quote.can_edit && (
          <div className="flex gap-2">
            <Link href={`/penawaran/${quote.id}/ubah`} className={BUTTON}>Ubah</Link>
            {confirming ? (
              <>
                <button onClick={remove} disabled={busy} className={`${BUTTON} bg-red-600 hover:bg-red-700`}>{busy ? <Busy>Menghapus…</Busy> : "Ya, hapus draf"}</button>
                <button onClick={() => setConfirming(false)} className={BUTTON_GHOST}>Batal</button>
              </>
            ) : (
              <button onClick={() => setConfirming(true)} className={BUTTON_GHOST}>Hapus</button>
            )}
          </div>
        )}
      </div>
      {error && <Alert>{error}</Alert>}
      {quote.needs_approval && (
        <Alert tone="success">Ada diskon di atas batas sales. Penawaran ini perlu persetujuan manajer sebelum dikirim.</Alert>
      )}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Produk</th>
                <th className="px-4 py-3 text-right font-medium">Jumlah</th>
                <th className="px-4 py-3 font-medium">Tingkat</th>
                <th className="px-4 py-3 text-right font-medium">Diskon tambahan</th>
                <th className="px-4 py-3 text-right font-medium">Harga satuan</th>
                <th className="px-4 py-3 text-right font-medium">Subtotal</th>
              </tr>
            </thead>
            <tbody>
              {quote.lines.map((l, i) => (
                <tr key={i} className="border-t border-slate-100 align-top">
                  <td className="px-4 py-2.5">
                    <p className="font-medium">{l.name}</p>
                    <p className="text-xs text-slate-500">{l.sku} · {l.unit}{l.unit_content && ` · ${l.unit_content}`}</p>
                    {l.status !== "ok" && <div className="mt-1"><CheckBadge status={l.status} reason={l.reason} approver={!quote.needs_approval} /></div>}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(l.qty)}</td>
                  <td className="px-4 py-2.5 text-slate-600">{l.tier_name ?? "–"}{l.tier_discount_pct > 0 && ` (−${formatPct(l.tier_discount_pct)}%)`}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{l.extra_discount_pct > 0 ? `${formatPct(l.extra_discount_pct)}%` : "–"}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {rupiah(l.unit_price)}
                    {l.unit_price !== l.base_price && <div className="text-xs text-slate-400 line-through">{rupiah(l.base_price)}</div>}
                  </td>
                  <td className="px-4 py-2.5 text-right font-medium tabular-nums">{rupiah(l.line_total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <dl className="ml-auto max-w-xs space-y-1 border-t border-slate-100 p-4 text-sm">
          <div className="flex justify-between"><dt className="text-slate-500">Harga dasar</dt><dd className="tabular-nums">{rupiah(quote.gross_total)}</dd></div>
          <div className="flex justify-between"><dt className="text-slate-500">Potongan</dt><dd className="tabular-nums">−{rupiah(quote.discount_total)}</dd></div>
          <div className="flex justify-between text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupiah(quote.total)}</dd></div>
          {showCost && quote.margin_pct != null && <div className="flex justify-between text-xs text-slate-500"><dt>Margin</dt><dd>{formatPct(quote.margin_pct)}%</dd></div>}
        </dl>
      </section>
      {quote.note && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-semibold">Catatan</h2>
          <p className="mt-1 whitespace-pre-line text-sm text-slate-700">{quote.note}</p>
        </section>
      )}
    </div>
  );
}
