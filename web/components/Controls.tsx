"use client";

import { useRef, useState, type InputHTMLAttributes, type ReactNode } from "react";

/* Pengganti kontrol bawaan browser: kotak pilih file, kolom angka dengan tombol −/+, dan tooltip. */

/** Kotak pilih file yang juga menerima file yang ditarik ke atasnya. */
export function FileDrop({ file, onFile, accept = ".csv", hint, invalid }: {
  file: File | null;
  onFile: (file: File | null) => void;
  accept?: string;
  hint: string;
  invalid?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const border = over ? "border-brand-600 bg-brand-50" : invalid ? "border-red-300 bg-red-50/60" : "border-slate-300 bg-slate-50/60 hover:border-brand-600 hover:bg-brand-50/50";
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={file ? `File dipilih: ${file.name}. Klik untuk mengganti.` : "Pilih file"}
      onClick={() => input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), input.current?.click())}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0] ?? null); }}
      className={`flex cursor-pointer items-center gap-3 rounded-xl border border-dashed px-4 py-3 outline-none transition focus-visible:ring-2 focus-visible:ring-brand-100 ${border}`}
    >
      <input ref={input} type="file" accept={accept} className="hidden" tabIndex={-1}
        onChange={(e) => { onFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white text-brand-700 shadow-sm ring-1 ring-slate-200">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} className="h-5 w-5" aria-hidden>
          {file ? (
            <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" strokeLinejoin="round" /><path d="M14 3v5h5M9 14l2 2 4-4" strokeLinecap="round" strokeLinejoin="round" /></>
          ) : (
            <><path d="M12 15V4M7.5 8.5 12 4l4.5 4.5" strokeLinecap="round" strokeLinejoin="round" /><path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4" strokeLinecap="round" /></>
          )}
        </svg>
      </span>
      <span className="min-w-0 flex-1 text-sm">
        {file ? (
          <>
            <span className="block truncate font-medium text-ink">{file.name}</span>
            <span className="block text-xs text-slate-500">{(file.size / 1024).toLocaleString("id-ID", { maximumFractionDigits: 1 })} KB · klik untuk mengganti</span>
          </>
        ) : (
          <>
            <span className="block font-medium text-ink">Pilih file atau tarik ke sini</span>
            <span className="block text-xs text-slate-500">{hint}</span>
          </>
        )}
      </span>
      {file && (
        <button type="button" aria-label="Batalkan file" onClick={(e) => { e.stopPropagation(); onFile(null); }}
          className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 hover:bg-white hover:text-red-600">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-4 w-4" aria-hidden><path d="M6 6l12 12M18 6 6 18" strokeLinecap="round" /></svg>
        </button>
      )}
    </div>
  );
}

type NumberProps = Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "value" | "onChange"> & {
  value: string;
  onValue: (value: string) => void;
  invalid?: boolean;
  /** Tampilkan tombol −/+ di kiri-kanan. */
  stepper?: boolean;
  suffix?: string;
};

/** Kolom angka tanpa panah bawaan browser; tombol −/+ opsional dan akhiran (mis. %). */
export function NumberField({ value, onValue, invalid, stepper, suffix, min, max, step = 1, className = "", ...props }: NumberProps) {
  const bump = (dir: 1 | -1) => {
    const current = Number(value) || 0;
    let next = Math.round((current + dir * Number(step)) * 100) / 100;
    if (min !== undefined) next = Math.max(Number(min), next);
    if (max !== undefined) next = Math.min(Number(max), next);
    onValue(String(next));
  };
  const frame = invalid ? "border-red-400 bg-red-50/60" : "border-slate-200 bg-white focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-100";
  const button = "grid w-8 shrink-0 place-items-center text-slate-400 transition hover:bg-slate-50 hover:text-brand-700 disabled:opacity-40";
  return (
    <div className={`flex items-stretch overflow-hidden rounded-xl border transition ${frame} ${className}`}>
      {stepper && (
        <button type="button" tabIndex={-1} aria-label="Kurangi" onClick={() => bump(-1)}
          disabled={min !== undefined && Number(value) <= Number(min)} className={`${button} border-r border-slate-100`}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.2} className="h-3.5 w-3.5" aria-hidden><path d="M6 12h12" strokeLinecap="round" /></svg>
        </button>
      )}
      <input {...props} type="number" inputMode="decimal" min={min} max={max} step={step} value={value}
        onChange={(e) => onValue(e.target.value)}
        onWheel={(e) => e.currentTarget.blur()}
        className={`w-full min-w-0 bg-transparent px-2.5 py-2.5 text-sm tabular-nums outline-none ${stepper ? "text-center" : ""}`} />
      {suffix && <span className="grid place-items-center pr-3 text-sm text-slate-400">{suffix}</span>}
      {stepper && (
        <button type="button" tabIndex={-1} aria-label="Tambah" onClick={() => bump(1)}
          disabled={max !== undefined && Number(value) >= Number(max)} className={`${button} border-l border-slate-100`}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.2} className="h-3.5 w-3.5" aria-hidden><path d="M12 6v12M6 12h12" strokeLinecap="round" /></svg>
        </button>
      )}
    </div>
  );
}

/** Tooltip sendiri (bukan atribut title bawaan browser); muncul saat hover atau fokus. */
export function Tooltip({ text, children, side = "top" }: { text: string; children: ReactNode; side?: "top" | "bottom" }) {
  return (
    <span className="group/tip relative inline-flex">
      {children}
      <span role="tooltip"
        className={`pointer-events-none absolute left-1/2 z-40 -translate-x-1/2 whitespace-nowrap rounded-md bg-ink px-2 py-1 text-xs font-medium text-white opacity-0 shadow-lg transition group-hover/tip:opacity-100 group-focus-within/tip:opacity-100 ${
          side === "top" ? "bottom-full mb-1.5" : "top-full mt-1.5"}`}>
        {text}
      </span>
    </span>
  );
}
