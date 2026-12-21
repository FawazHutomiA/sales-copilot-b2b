"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import type { AnalyticsResult } from "@/lib/api";
import { isMoneyColumn, ResultChart } from "./Charts";

const numberFormat = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });
function cell(money: boolean, value: string | number | null): string {
  if (value === null) return "–";
  if (typeof value === "number") {
    if (!money) return numberFormat.format(value);
    return `${value < 0 ? "−" : ""}Rp${numberFormat.format(Math.abs(value))}`;
  }
  return value;
}

/** Satu hasil query: grafik (jika ada), tabel, dan SQL yang dijalankan. */
export function ResultBlock({ result }: { result: AnalyticsResult }) {
  const [showSql, setShowSql] = useState(false);
  const [view, setView] = useState<"chart" | "table">(result.chart ? "chart" : "table");
  const numeric = result.columns.map((_, i) => result.rows.some((r) => typeof r[i] === "number"));
  const money = result.columns.map((c, i) => numeric[i] && isMoneyColumn(c, result.rows.map((r) => r[i]), result.sql));
  return (
    <figure className="mt-3 overflow-hidden rounded-2xl border border-slate-200">
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-2.5">
        <span className="text-sm font-semibold">{result.title}</span>
        <span className="flex items-center gap-1 text-xs">
          {result.chart && (
            <span className="mr-1 inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
              {(["chart", "table"] as const).map((v) => (
                <button key={v} onClick={() => setView(v)} aria-pressed={view === v}
                  className={`rounded-md px-2 py-1 font-medium transition ${view === v ? "bg-brand-50 text-brand-800" : "text-slate-500 hover:text-ink"}`}>
                  {v === "chart" ? "Grafik" : "Tabel"}
                </button>
              ))}
            </span>
          )}
          <button onClick={() => setShowSql((s) => !s)} aria-expanded={showSql}
            className="rounded-md px-2 py-1 font-medium text-slate-500 transition hover:bg-white hover:text-brand-700">
            {showSql ? "Sembunyikan query" : "Lihat query"}
          </button>
        </span>
      </figcaption>
      {showSql && (
        <pre className="max-h-56 overflow-auto border-b border-slate-100 bg-ink px-4 py-3 font-mono text-xs leading-relaxed text-emerald-100 whitespace-pre-wrap">{result.sql}</pre>
      )}
      {view === "chart" && result.chart ? (
        <div className="px-4 py-4">
          <ResultChart sql={result.sql} columns={result.columns} rows={result.rows} chart={result.chart} title={result.title} />
        </div>
      ) : (
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white text-left text-xs text-slate-500 shadow-[0_1px_0_#f1f5f9]">
              <tr>{result.columns.map((c, i) => <th key={i} className={`px-4 py-2 font-medium ${numeric[i] ? "text-right" : ""}`}>{c}</th>)}</tr>
            </thead>
            <tbody>
              {result.rows.length === 0 && (
                <tr><td colSpan={result.columns.length || 1} className="px-4 py-6 text-center text-slate-500">Tidak ada baris.</td></tr>
              )}
              {result.rows.map((row, r) => (
                <tr key={r} className="border-t border-slate-100">
                  {row.map((v, i) => (
                    <td key={i} className={`px-4 py-1.5 ${numeric[i] ? "text-right tabular-nums" : ""}`}>{cell(money[i], v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {result.row_count > result.rows.length && (
        <p className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">Menampilkan {result.rows.length} dari {result.row_count} baris.</p>
      )}
    </figure>
  );
}

/** Tab di atas halaman analitik. */
export function AnalyticsTabs() {
  const pathname = usePathname();
  const tabs = [
    { href: "/analitik", label: "Dashboard" },
    { href: "/analitik/tanya", label: "Tanya data" },
    { href: "/analitik/data", label: "Data penjualan" },
  ];
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <h1 className="text-2xl font-semibold">Analitik</h1>
      <nav className="inline-flex rounded-xl border border-slate-200 bg-white p-1" aria-label="Bagian analitik">
        {tabs.map((t) => (
          <Link key={t.href} href={t.href} aria-current={pathname === t.href ? "page" : undefined}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${pathname === t.href ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:text-ink"}`}>
            {t.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
