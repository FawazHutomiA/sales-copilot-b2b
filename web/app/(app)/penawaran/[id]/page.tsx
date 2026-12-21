"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckBadge, StatusBadge } from "@/components/QuoteBits";
import { QuoteHistory, ShareBox, TextArea } from "@/components/ApprovalBits";
import { NumberField } from "@/components/Controls";
import { useMe } from "@/components/Session";
import { Alert, BUTTON, BUTTON_GHOST } from "@/components/ui";
import { api, formatDate, formatNumber, formatPct, rupiah, type Preview, type Quote } from "@/lib/api";
import { Busy, PageSkeleton } from "@/components/Loading";

const BUTTON_DANGER = `${BUTTON} bg-red-600 hover:bg-red-700`;

export default function QuotePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const me = useMe();
  const showCost = me.permissions.includes("manage_catalog");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  // Isian form pengajuan atau keputusan
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState("");
  const [discounts, setDiscounts] = useState<Record<number, string>>({});
  const [preview, setPreview] = useState<Preview | null>(null);

  useEffect(() => {
    api<Quote>(`/api/quotes/${encodeURIComponent(id)}`).then(setQuote).catch((e) => setError((e as Error).message));
  }, [id]);

  const deciding = quote?.can_decide ?? false;
  const changed = quote ? quote.lines.filter((l) => discounts[l.position] !== undefined
    && Number(discounts[l.position]) !== l.extra_discount_pct) : [];
  const changeKey = changed.map((l) => `${l.position}:${discounts[l.position]}`).join("|");

  // Hitung ulang total saat manajer mengubah diskon, dengan aturan yang sama seperti saat menyimpan.
  useEffect(() => {
    if (!quote || !deciding || !changeKey) { setPreview(null); return; }
    const timer = setTimeout(() => {
      api<Preview>("/api/quotes/preview", "POST", {
        customer_id: quote.customer.id,
        lines: quote.lines.map((l) => ({ product_id: l.product_id, qty: l.qty,
          discount_pct: Number(discounts[l.position] ?? l.extra_discount_pct) || 0 })),
      }).then(setPreview).catch(() => setPreview(null));
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [changeKey, deciding, quote]);

  async function act(name: string, path: string, method: "POST" | "DELETE", body?: unknown) {
    setBusy(name);
    setError("");
    try {
      if (method === "DELETE") {
        await api(path, "DELETE");
        router.replace("/penawaran");
        return;
      }
      const next = await api<Quote>(path, "POST", body ?? {});
      setQuote(next);
      setNote("");
      setNoteError("");
      setDiscounts({});
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(null);
  }

  function requireNote(label: string): boolean {
    if (note.trim().length < 5) {
      setNoteError(`${label} wajib diisi (minimal 5 karakter).`);
      return false;
    }
    setNoteError("");
    return true;
  }

  if (!quote) return error ? <Alert>{error}</Alert> : <PageSkeleton />;
  const q = quote;
  const hasDocument = ["approved", "sent", "expired"].includes(q.status);
  const priced = preview?.lines;
  const blocked = priced?.some((l) => l.status === "rejected") ?? false;
  const margin = preview?.summary.margin_pct ?? q.margin_pct;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href="/penawaran" className="text-sm text-slate-500 hover:text-ink">← Penawaran</Link>
          <h1 className="mt-1 flex items-center gap-3 text-2xl font-semibold">
            <span className="font-mono">{q.number}</span> <StatusBadge status={q.status} />
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            {q.customer.name}{q.customer.city && ` · ${q.customer.city}`} · dibuat {formatDate(q.created_at)} oleh {q.sales.name} · berlaku sampai {formatDate(q.valid_until)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {hasDocument && (
            <a href={`/api/quotes/${q.id}/pdf`} className={BUTTON_GHOST}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-4 w-4" aria-hidden>
                <path d="M12 4v11m0 0l-4-4m4 4l4-4M5 20h14" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Unduh PDF
            </a>
          )}
          {q.can_edit && (
            <Link href={`/penawaran/${q.id}/ubah`} className={q.status === "rejected" ? BUTTON : BUTTON_GHOST}>
              {q.status === "rejected" ? "Revisi" : "Ubah"}
            </Link>
          )}
          {q.can_delete && (confirming ? (
            <>
              <button onClick={() => act("delete", `/api/quotes/${q.id}`, "DELETE")} disabled={!!busy} className={BUTTON_DANGER}>
                {busy === "delete" ? <Busy>Menghapus…</Busy> : "Ya, hapus draf"}
              </button>
              <button onClick={() => setConfirming(false)} className={BUTTON_GHOST}>Batal</button>
            </>
          ) : (
            <button onClick={() => setConfirming(true)} className={BUTTON_GHOST}>Hapus</button>
          ))}
        </div>
      </div>

      {error && <Alert>{error}</Alert>}

      {q.status === "rejected" && (
        <div className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-semibold">Ditolak oleh {q.decided_by}{q.decided_at && ` · ${formatDate(q.decided_at)}`}</p>
          <p className="mt-1 whitespace-pre-line">{q.decision_note}</p>
          {q.can_edit && <p className="mt-2 text-red-700">Revisi penawaran sesuai catatan, lalu ajukan lagi.</p>}
        </div>
      )}
      {q.status === "pending_approval" && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <p className="font-semibold">
            {deciding ? `${q.sales.name} meminta persetujuan` : "Menunggu persetujuan manajer"}
            {q.submitted_at && ` · diajukan ${formatDate(q.submitted_at)}`}
          </p>
          {q.submit_note && <p className="mt-1 whitespace-pre-line"><span className="text-amber-700">Alasan diskon:</span> {q.submit_note}</p>}
        </div>
      )}
      {q.status === "draft" && q.needs_approval && (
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
                <th className={`px-4 py-3 text-right font-medium ${deciding ? "w-44" : ""}`}>Diskon tambahan</th>
                <th className="px-4 py-3 text-right font-medium">Harga satuan</th>
                <th className="px-4 py-3 text-right font-medium">Subtotal</th>
              </tr>
            </thead>
            <tbody>
              {q.lines.map((l, i) => {
                const live = priced?.[i];
                const status = live?.status ?? l.status;
                const reason = live?.reason ?? l.reason;
                const unitPrice = live?.unit_price ?? l.unit_price;
                return (
                  <tr key={l.position} className="border-t border-slate-100 align-top">
                    <td className="px-4 py-2.5">
                      <p className="font-medium">{l.name}</p>
                      <p className="text-xs text-slate-500">{l.sku} · {l.unit}{l.unit_content && ` · ${l.unit_content}`}</p>
                      {status !== "ok" && (q.status === "draft" || q.status === "pending_approval" || q.status === "rejected") && (
                        <div className="mt-1"><CheckBadge status={status} reason={reason} approver={!q.needs_approval || deciding} /></div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(l.qty)}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-slate-600">{l.tier_name ?? "–"}{l.tier_discount_pct > 0 && ` (−${formatPct(l.tier_discount_pct)}%)`}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {deciding ? (
                        <NumberField value={discounts[l.position] ?? String(l.extra_discount_pct)} min={0} max={100} step={0.5}
                          suffix="%" stepper aria-label={`Diskon ${l.name}`}
                          onValue={(v) => setDiscounts((d) => ({ ...d, [l.position]: v }))} />
                      ) : l.extra_discount_pct > 0 ? `${formatPct(l.extra_discount_pct)}%` : "–"}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">
                      {rupiah(unitPrice)}
                      {unitPrice !== l.base_price && <div className="text-xs text-slate-400 line-through">{rupiah(l.base_price)}</div>}
                    </td>
                    <td className="px-4 py-2.5 text-right font-medium tabular-nums">{rupiah(live?.line_total ?? l.line_total)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <dl className="ml-auto max-w-xs space-y-1 border-t border-slate-100 p-4 text-sm">
          <div className="flex justify-between"><dt className="text-slate-500">Harga dasar</dt><dd className="tabular-nums">{rupiah(preview?.summary.gross_total ?? q.gross_total)}</dd></div>
          <div className="flex justify-between"><dt className="text-slate-500">Potongan</dt><dd className="tabular-nums">−{rupiah(preview?.summary.discount_total ?? q.discount_total)}</dd></div>
          <div className="flex justify-between text-base font-semibold">
            <dt>Total</dt>
            <dd className="text-right tabular-nums">
              {rupiah(preview?.summary.total ?? q.total)}
              {preview && <div className="text-xs font-normal text-slate-400 line-through">{rupiah(q.total)}</div>}
            </dd>
          </div>
          {showCost && margin != null && (
            <div className="flex justify-between text-xs text-slate-500"><dt>Margin</dt><dd>{formatPct(margin)}%</dd></div>
          )}
        </dl>
      </section>

      {q.note && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-semibold">Catatan untuk pelanggan</h2>
          <p className="mt-1 whitespace-pre-line text-sm text-slate-700">{q.note}</p>
        </section>
      )}

      {q.can_submit && (
        <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
          <div>
            <h2 className="text-sm font-semibold">{q.needs_approval ? "Ajukan persetujuan" : "Finalkan penawaran"}</h2>
            <p className="mt-0.5 text-sm text-slate-500">
              {q.needs_approval
                ? "Manajer akan melihat alasan ini bersama margin dan riwayat pembelian pelanggan."
                : "Semua diskon masih dalam wewenang Anda, jadi penawaran langsung disetujui dan siap dikirim."}
            </p>
          </div>
          {q.needs_approval && (
            <TextArea label="Alasan diskon" value={note} onValue={setNote} error={noteError}
              placeholder="Contoh: pelanggan membandingkan dengan harga distributor lain, order rutin tiap bulan." />
          )}
          <button disabled={!!busy} className={BUTTON}
            onClick={() => (!q.needs_approval || requireNote("Alasan diskon")) && act("submit", `/api/quotes/${q.id}/submit`, "POST", { note })}>
            {busy === "submit" ? <Busy>Mengirim…</Busy> : q.needs_approval ? "Ajukan ke manajer" : "Finalkan"}
          </button>
        </section>
      )}

      {deciding && (
        <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
          <div>
            <h2 className="text-sm font-semibold">Keputusan</h2>
            <p className="mt-0.5 text-sm text-slate-500">
              Ubah diskon di tabel jika perlu; harga dihitung ulang dengan aturan perusahaan. Alasan wajib diisi saat menolak.
            </p>
          </div>
          {changed.length > 0 && (
            <p className="text-sm text-slate-600">
              Diubah: {changed.map((l) => `${l.name} ${formatPct(l.extra_discount_pct)}% → ${discounts[l.position] || 0}%`).join(", ")}
            </p>
          )}
          {blocked && <Alert>Ada baris yang melanggar aturan. Kurangi diskonnya sebelum menyetujui.</Alert>}
          <TextArea label="Catatan untuk sales" value={note} onValue={setNote} error={noteError}
            placeholder="Opsional saat menyetujui; wajib saat menolak." />
          <div className="flex flex-wrap gap-2">
            <button disabled={!!busy || blocked} className={BUTTON}
              onClick={() => act("approve", `/api/quotes/${q.id}/approve`, "POST", {
                note,
                discounts: Object.fromEntries(changed.map((l) => [String(l.position), Number(discounts[l.position]) || 0])),
              })}>
              {busy === "approve" ? <Busy>Menyimpan…</Busy> : changed.length ? "Setujui dengan perubahan" : "Setujui"}
            </button>
            <button disabled={!!busy} className={`${BUTTON_GHOST} text-red-700 hover:bg-red-50`}
              onClick={() => requireNote("Alasan penolakan") && act("reject", `/api/quotes/${q.id}/reject`, "POST", { note })}>
              {busy === "reject" ? <Busy>Menolak…</Busy> : "Tolak"}
            </button>
          </div>
        </section>
      )}

      {(q.status === "approved" || q.status === "sent") && q.decision_note && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 text-sm">
          <h2 className="font-semibold">Catatan dari {q.decided_by}</h2>
          <p className="mt-1 whitespace-pre-line text-slate-700">{q.decision_note}</p>
        </section>
      )}

      {q.can_share && (
        <ShareBox quote={q} busy={busy === "share"} onShare={() => act("share", `/api/quotes/${q.id}/share`, "POST")} />
      )}
      {q.status === "expired" && (
        <Alert>Masa berlaku penawaran ini sudah lewat. Buat penawaran baru dengan harga terbaru.</Alert>
      )}

      <QuoteHistory events={q.history} />
    </div>
  );
}
