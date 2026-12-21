"use client";

import Link from "next/link";
import { Fragment, type ReactNode } from "react";

import { formatPct, rupiah, type ChatProposal } from "@/lib/api";
import { Busy } from "./Loading";
import { CheckBadge } from "./QuoteBits";
import { BUTTON } from "./ui";

/* ---------------------------------------------------------------- teks jawaban */

function inline(text: string): ReactNode[] {
  // Hanya **tebal**; semua lainnya ditampilkan sebagai teks biasa (tidak ada HTML dari model).
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4
      ? <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>
      : <Fragment key={i}>{part}</Fragment>,
  );
}

type Item = { text: string; children: string[] };
type List = { ordered: boolean; items: Item[] };

function ListBlock({ list }: { list: List }) {
  const Tag = list.ordered ? "ol" : "ul";
  return (
    <Tag className={`space-y-1 pl-5 ${list.ordered ? "list-decimal" : "list-disc"} marker:text-slate-400`}>
      {list.items.map((item, i) => (
        <li key={i}>
          {inline(item.text)}
          {item.children.length > 0 && (
            <ul className="mt-0.5 list-[circle] space-y-0.5 pl-5 text-slate-600 marker:text-slate-300">
              {item.children.map((child, j) => <li key={j}>{inline(child)}</li>)}
            </ul>
          )}
        </li>
      ))}
    </Tag>
  );
}

/** Teks jawaban model: paragraf, daftar berbutir/bernomor (satu tingkat anak), dan teks tebal. */
export function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: List | null = null;
  const flush = () => {
    if (list) blocks.push(<ListBlock key={blocks.length} list={list} />);
    list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const match = line.match(/^(\s*)(?:([-*•])|(\d+)[.)])\s+(.*)$/);
    if (match) {
      const [, indent, , number, content] = match;
      const current = list as List | null;
      if (indent.length >= 2 && current && current.items.length) {
        current.items[current.items.length - 1].children.push(content);
        continue;
      }
      const ordered = number !== undefined;
      if (current && current.ordered !== ordered) flush();
      list ??= { ordered, items: [] };
      list.items.push({ text: content, children: [] });
      continue;
    }
    if (!line.trim()) continue; // baris kosong di antara butir tidak memutus daftar
    flush();
    blocks.push(<p key={blocks.length}>{inline(line)}</p>);
  }
  flush();
  return <div className="space-y-2 leading-relaxed">{blocks}</div>;
}

/* ---------------------------------------------------------------- kartu usulan */

export function ProposalCard({ proposal, current, approver, busy, onConfirm }: {
  proposal: ChatProposal;
  /** Usulan terbaru di percakapan; hanya ini yang bisa dikonfirmasi. */
  current: boolean;
  approver: boolean;
  busy: boolean;
  onConfirm: () => void;
}) {
  const s = proposal.summary;
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-2.5">
        <div className="text-sm">
          <span className="text-slate-500">Usulan penawaran untuk </span>
          <span className="font-semibold">{proposal.customer.name}</span>
        </div>
        <span className="text-xs text-slate-500">Berlaku {proposal.valid_days} hari setelah disimpan</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr>
              <th className="px-4 py-2 font-medium">Produk</th>
              <th className="px-3 py-2 text-right font-medium">Jumlah</th>
              <th className="px-3 py-2 font-medium">Tingkat & diskon</th>
              <th className="px-3 py-2 text-right font-medium">Harga satuan</th>
              <th className="px-4 py-2 text-right font-medium">Subtotal</th>
            </tr>
          </thead>
          <tbody>
            {proposal.lines.map((line, i) => (
              <tr key={i} className="border-t border-slate-100 align-top">
                <td className="px-4 py-2.5">
                  <div className="font-medium">{line.name}</div>
                  <div className="text-xs text-slate-500">{line.sku}{line.unit_content && ` · ${line.unit_content}`}</div>
                  {line.status !== "ok" && <div className="mt-1.5"><CheckBadge status={line.status} reason={line.reason} approver={approver} /></div>}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{line.qty} {line.unit}</td>
                <td className="whitespace-nowrap px-3 py-2.5 text-slate-600">
                  {line.tier_name ?? "Eceran"}{line.tier_discount_pct > 0 && <> −{formatPct(line.tier_discount_pct)}%</>}
                  {line.extra_discount_pct > 0 && <div className="text-xs">+ diskon {formatPct(line.extra_discount_pct)}%</div>}
                </td>
                <td className="px-3 py-2.5 text-right tabular-nums">
                  {rupiah(line.unit_price)}
                  {line.unit_price !== line.base_price && <div className="text-xs text-slate-400 line-through">{rupiah(line.base_price)}</div>}
                </td>
                <td className="px-4 py-2.5 text-right font-medium tabular-nums">{rupiah(line.line_total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-end justify-between gap-4 border-t border-slate-100 px-4 py-3">
        <div className="space-y-1.5 text-xs">
          {proposal.stock_warnings.map((w) => (
            <p key={w} className="flex items-start gap-1.5 text-amber-700">
              <span aria-hidden>⚠</span>Stok kurang: {w}
            </p>
          ))}
          {proposal.needs_approval && <p className="text-amber-700">Diskon di atas batas sales: setelah disimpan, draf perlu persetujuan manajer.</p>}
          {!proposal.can_save && <p className="text-red-600">Ada baris yang melanggar aturan, jadi usulan ini belum bisa disimpan.</p>}
        </div>
        <dl className="min-w-52 space-y-0.5 text-sm">
          <div className="flex justify-between gap-6 text-slate-500"><dt>Potongan</dt><dd className="tabular-nums">−{rupiah(s.discount_total)}</dd></div>
          <div className="flex justify-between gap-6 text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupiah(s.total)}</dd></div>
          {s.margin_pct != null && <div className="flex justify-between gap-6 text-xs text-slate-500"><dt>Margin</dt><dd>{formatPct(s.margin_pct)}%</dd></div>}
        </dl>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 bg-slate-50/50 px-4 py-3">
        {proposal.saved_quote ? (
          <p className="flex items-center gap-2 text-sm text-brand-800">
            <span className="grid h-5 w-5 place-items-center rounded-full bg-brand-100 text-xs">✓</span>
            Tersimpan sebagai{" "}
            <Link href={`/penawaran/${proposal.saved_quote.id}`} className="font-semibold underline underline-offset-2">{proposal.saved_quote.number}</Link>
          </p>
        ) : current ? (
          <>
            <button onClick={onConfirm} disabled={busy || !proposal.can_save} className={BUTTON}>
              {busy ? <Busy>Menyimpan…</Busy> : "Konfirmasi & simpan draf"}
            </button>
            <p className="text-xs text-slate-500">Draf baru tersimpan setelah Anda menekan tombol ini. Asisten tidak bisa menyimpan sendiri.</p>
          </>
        ) : (
          <p className="text-xs text-slate-400">Usulan ini sudah diganti usulan yang lebih baru.</p>
        )}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- indikator mengetik */

export function Thinking({ label = "Menyusun penawaran…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 text-sm text-slate-500" role="status">
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-2 w-2 animate-bounce rounded-full bg-brand-600/70" style={{ animationDelay: `${i * 140}ms` }} />
        ))}
      </span>
      {label}
    </div>
  );
}
