"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";

/**
 * Grafik sederhana tanpa pustaka: satu seri, warna brand, garis 2px, batang ≤24px dengan ujung bulat 4px,
 * grid hairline, tooltip saat hover dan fokus. Label diisi lewat React (teks, bukan HTML).
 */

const SERIES = "var(--color-brand-600)";
const GRID = "#e8edeb";
const AXIS_TEXT = "#64748b";

const compact = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });

/** Rp1,2 jt · Rp345 rb · Rp2,4 M */
export function rupiahShort(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "−" : "";
  if (abs >= 1e12) return `${sign}Rp${compact.format(abs / 1e12)} T`;
  if (abs >= 1e9) return `${sign}Rp${compact.format(abs / 1e9)} M`;
  if (abs >= 1e6) return `${sign}Rp${compact.format(abs / 1e6)} jt`;
  if (abs >= 1e3) return `${sign}Rp${compact.format(abs / 1e3)} rb`;
  return `${sign}Rp${compact.format(abs)}`;
}

export function numberShort(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1e9) return `${compact.format(value / 1e9)} M`;
  if (abs >= 1e6) return `${compact.format(value / 1e6)} jt`;
  if (abs >= 1e4) return `${compact.format(value / 1e3)} rb`;
  return compact.format(value);
}

const MONEY_NAME = /pendapatan|total|omzet|penjualan|margin|potongan|target|realisasi|harga|nilai|biaya|rupiah|selisih/i;
const COUNT_NAME = /jumlah|qty|kuantitas|faktur|banyak|count|stok|persen|pct|rasio|hari|bulan|tahun|urutan|rank/i;
const MONEY_SOURCE = /pendapatan|total|margin|potongan|target|realisasi|harga|nilai/i;

/** Kolom berisi rupiah? Nama kolom bebas (model bisa menamai "nov", "des"), jadi lihat juga SQL dan nilainya. */
export function isMoneyColumn(column: string, values: unknown[], sql: string): boolean {
  if (MONEY_NAME.test(column)) return true;
  if (COUNT_NAME.test(column) || !MONEY_SOURCE.test(sql)) return false;
  const numbers = values.filter((v): v is number => typeof v === "number");
  return numbers.length > 0 && numbers.every((v) => Number.isInteger(v)) && numbers.some((v) => Math.abs(v) >= 1000);
}

/** Batas sumbu yang bulat: 0 sampai angka 1/2/2,5/5 × 10^n di atas nilai terbesar. */
function niceTicks(max: number, whole = false, count = 4): number[] {
  if (max <= 0) return [0];
  const raw = whole ? Math.max(max / count, 1) : max / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = (whole ? [1, 2, 5, 10] : [1, 2, 2.5, 5, 10]).map((m) => m * power).find((s) => s >= raw) ?? raw;
  const top = Math.ceil(max / step) * step;
  return Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
}

function Tip({ x, y, children, width }: { x: number; y: number; children: ReactNode; width: number }) {
  const left = Math.min(Math.max(x, 70), width - 70);
  return (
    <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-lg bg-ink px-2.5 py-1.5 text-xs text-white shadow-lg"
      style={{ left, top: y - 8 }}>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------- garis

export type Point = { label: string; value: number };

export function LineChart({ points, format = rupiahShort, height = 220, label, whole }: {
  points: Point[];
  format?: (v: number) => string;
  height?: number;
  label: string;
  /** Nilai berupa hitungan: sumbu hanya memakai bilangan bulat. */
  whole?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const gradient = useId();
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const pad = { top: 16, right: 16, bottom: 28, left: 56 };
  const ticks = niceTicks(Math.max(...points.map((p) => p.value), 0), whole);
  const top = ticks[ticks.length - 1] || 1;
  const innerW = Math.max(width - pad.left - pad.right, 10);
  const innerH = height - pad.top - pad.bottom;
  const x = (i: number) => pad.left + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const y = (v: number) => pad.top + innerH - (Math.max(v, 0) / top) * innerH;
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const area = `${path} L${x(points.length - 1)},${y(0)} L${x(0)},${y(0)} Z`;
  const every = Math.ceil(points.length / Math.max(1, Math.floor(innerW / 64)));
  const last = points.length - 1;

  function pick(clientX: number) {
    const box = ref.current?.getBoundingClientRect();
    if (!box || !points.length) return;
    const rel = clientX - box.left - pad.left;
    setHover(Math.min(last, Math.max(0, Math.round((rel / innerW) * last))));
  }

  return (
    <div ref={ref} className="relative w-full min-w-0 overflow-visible" role="img" aria-label={label} tabIndex={0}
      onPointerMove={(e) => pick(e.clientX)} onPointerLeave={() => setHover(null)}
      onFocus={() => setHover(last)} onBlur={() => setHover(null)}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? last) - 1));
        if (e.key === "ArrowRight") setHover((h) => Math.min(last, (h ?? 0) + 1));
      }}>
      <svg width={width} height={height} className="block max-w-full overflow-visible">
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor={SERIES} stopOpacity={0.12} />
            <stop offset="1" stopColor={SERIES} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
            <text x={pad.left - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={AXIS_TEXT} className="tabular-nums">{format(t)}</text>
          </g>
        ))}
        {points.map((p, i) => ((i % every === 0 && last - i >= every) || i === last) && (
          <text key={p.label} x={x(i)} y={height - 8} textAnchor="middle" fontSize={11} fill={AXIS_TEXT}>{p.label}</text>
        ))}
        {points.length > 1 && <path d={area} fill={`url(#${gradient})`} />}
        <path d={path} fill="none" stroke={SERIES} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={pad.top} y2={y(0)} stroke={AXIS_TEXT} strokeWidth={1} opacity={0.5} />}
        {[hover ?? last].map((i) => points[i] && (
          <circle key={i} cx={x(i)} cy={y(points[i].value)} r={4.5} fill={SERIES} stroke="#fff" strokeWidth={2} />
        ))}
      </svg>
      {hover !== null && points[hover] && (
        <Tip x={x(hover)} y={y(points[hover].value)} width={width}>
          <b className="font-semibold">{format(points[hover].value)}</b>
          <span className="ml-1.5 text-white/70">{points[hover].label}</span>
        </Tip>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- batang horizontal

export type Bar = { label: string; value: number; hint?: string };

/** Batang horizontal: nama di kiri, nilai di ujung batang, detail di tooltip. */
export function BarList({ bars, format = rupiahShort, label }: { bars: Bar[]; format?: (v: number) => string; label: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...bars.map((b) => Math.abs(b.value)), 0) || 1;
  return (
    <ul className="space-y-2" aria-label={label}>
      {bars.map((b, i) => (
        <li key={`${b.label}-${i}`} className="relative grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] sm:grid-cols-[minmax(0,9rem)_1fr] items-center gap-3 text-sm"
          tabIndex={0} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}
          onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
          <span className="truncate text-slate-600">{b.label}</span>
          <span className="flex min-w-0 items-center gap-2">
            {/* 5,5rem disisihkan untuk angka, supaya panjang batang selalu sebanding di layar sempit. */}
            <span className="h-5 shrink-0 rounded-r-[4px] transition-opacity"
              style={{ width: `calc((100% - 5.5rem) * ${Math.max(Math.abs(b.value) / max, b.value ? 0.01 : 0)})`, background: b.value < 0 ? "#dc2626" : SERIES, opacity: hover === null || hover === i ? 1 : 0.55 }} />
            <span className="shrink-0 text-xs font-medium tabular-nums text-ink">{format(b.value)}</span>
          </span>
          {hover === i && b.hint && (
            <span className="pointer-events-none absolute left-40 top-0 z-10 -translate-y-full rounded-lg bg-ink px-2.5 py-1.5 text-xs text-white shadow-lg">
              {b.hint}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- meter

/** Capaian terhadap target: isi = realisasi, lintasan = langkah lebih terang dari warna yang sama. */
export function Meter({ value, target }: { value: number; target: number }) {
  const pct = target > 0 ? (value / target) * 100 : 0;
  const fill = pct >= 100 ? SERIES : pct >= 70 ? "#d97706" : "#dc2626";
  return (
    <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="meter" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-full rounded-full" style={{ width: `${Math.min(pct, 100)}%`, background: fill }} />
    </div>
  );
}

// ---------------------------------------------------------------- grafik dari hasil query

/** Grafik untuk hasil analitik: garis atau batang dari kolom x dan y yang dipilih model. */
export function ResultChart({ columns, rows, chart, title, sql }: {
  sql: string;
  columns: string[];
  rows: (string | number | null)[][];
  chart: { type: "bar" | "line"; x: string; y: string };
  title: string;
}) {
  const xi = columns.indexOf(chart.x);
  const yi = columns.indexOf(chart.y);
  if (xi < 0 || yi < 0) return null;
  const money = isMoneyColumn(chart.y, rows.map((r) => r[yi]), sql);
  const format = money ? rupiahShort : numberShort;
  const data = rows.slice(0, 40).map((r) => ({ label: String(r[xi] ?? "–"), value: Number(r[yi] ?? 0) }));
  if (chart.type === "line") return <LineChart points={data} format={format} label={title} />;
  return <BarList bars={data.slice(0, 15)} format={format} label={title} />;
}
