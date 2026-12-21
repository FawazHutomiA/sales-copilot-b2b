"use client";

import { useState } from "react";
import { formatPct, type Quote, type QuoteEvent } from "@/lib/api";
import { FieldError, INVALID } from "./FormErrors";
import { Busy } from "./Loading";
import { BUTTON, BUTTON_GHOST, INPUT } from "./ui";

/** Kolom teks beberapa baris. Error dari pemeriksaan saat tombol diklik. */
export function TextArea({ label, value, onValue, error, placeholder }: {
  label: string;
  value: string;
  onValue: (value: string) => void;
  error?: string;
  placeholder?: string;
}) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium text-ink">{label}</span>
      <textarea value={value} onChange={(e) => onValue(e.target.value)} rows={3} maxLength={500} placeholder={placeholder}
        className={`${INPUT} resize-y ${error ? INVALID : ""}`} />
      <FieldError message={error} />
    </label>
  );
}

const when = (iso: string) =>
  new Date(iso).toLocaleString("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Link untuk pelanggan: dibuat sekali, lalu bisa disalin atau dibuka. */
export function ShareBox({ quote, busy, onShare }: { quote: Quote; busy: boolean; onShare: () => void }) {
  const [copied, setCopied] = useState(false);
  const url = quote.share_path && typeof window !== "undefined" ? `${window.location.origin}${quote.share_path}` : "";

  async function copy() {
    await navigator.clipboard.writeText(url).catch(() => null);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <section className="space-y-3 rounded-2xl border border-brand-100 bg-brand-50/60 p-5">
      <div>
        <h2 className="text-sm font-semibold">Kirim ke pelanggan</h2>
        <p className="mt-0.5 text-sm text-slate-600">
          {url
            ? "Bagikan link ini lewat WhatsApp atau email. Pelanggan bisa melihat dan mengunduh PDF tanpa login."
            : "Buat link khusus untuk pelanggan. Penawaran akan ditandai terkirim."}
        </p>
      </div>
      {url ? (
        <>
          <div className="flex flex-wrap gap-2">
            <input readOnly value={url} onFocus={(e) => e.currentTarget.select()} className={`${INPUT} min-w-0 flex-1 font-mono text-xs`} />
            <button onClick={copy} className={BUTTON}>{copied ? "Tersalin ✓" : "Salin link"}</button>
            <a href={quote.share_path} target="_blank" rel="noopener" className={BUTTON_GHOST}>Buka</a>
          </div>
          <p className="text-xs text-slate-500">
            {quote.viewed_at ? `Dibuka pelanggan ${when(quote.viewed_at)}.` : "Belum dibuka pelanggan."}
          </p>
        </>
      ) : (
        <button onClick={onShare} disabled={busy} className={BUTTON}>{busy ? <Busy>Membuat link…</Busy> : "Buat link pelanggan"}</button>
      )}
    </section>
  );
}

const LABEL: Record<QuoteEvent["action"], string> = {
  "quote.created": "Draf dibuat",
  "quote.updated": "Draf diubah",
  "quote.revised": "Direvisi setelah ditolak",
  "quote.submitted": "Diajukan untuk persetujuan",
  "quote.finalized": "Difinalkan (dalam wewenang)",
  "quote.approved": "Disetujui",
  "quote.rejected": "Ditolak",
  "quote.shared": "Link pelanggan dibuat",
  "quote.viewed": "Dibuka pelanggan",
};

const DOT: Partial<Record<QuoteEvent["action"], string>> = {
  "quote.approved": "bg-brand-600",
  "quote.finalized": "bg-brand-600",
  "quote.rejected": "bg-red-500",
  "quote.submitted": "bg-amber-500",
  "quote.shared": "bg-sky-500",
  "quote.viewed": "bg-sky-500",
};

/** Jejak audit penawaran: siapa melakukan apa dan kapan. */
export function QuoteHistory({ events }: { events: QuoteEvent[] }) {
  if (events.length === 0) return null;
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <h2 className="text-sm font-semibold">Riwayat</h2>
      <ol className="mt-3 space-y-3">
        {events.map((e, i) => (
          <li key={i} className="flex gap-3 text-sm">
            <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${DOT[e.action] ?? "bg-slate-300"}`} />
            <div>
              <p>
                <span className="font-medium">{LABEL[e.action] ?? e.action}</span>
                <span className="text-slate-500"> · {e.user ?? "pelanggan"} · {when(e.at)}</span>
              </p>
              {e.changes.length > 0 && (
                <p className="text-slate-600">
                  Diskon diubah: {e.changes.map((c) => `${c.product} ${formatPct(c.from)}% → ${formatPct(c.to)}%`).join(", ")}
                </p>
              )}
              {e.note && <p className="whitespace-pre-line text-slate-600">“{e.note}”</p>}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
