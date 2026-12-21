"use client";

import Link from "next/link";
import { useState } from "react";
import { api, type Overview } from "@/lib/api";
import { Alert, BUTTON_GHOST } from "./ui";

type Steps = NonNullable<Overview["onboarding"]>;

const STEPS: { key: keyof Steps; title: string; note: string; href: string; action: string }[] = [
  { key: "template", title: "Pilih bidang usaha", note: "Mengisi aturan diskon, tingkat harga, dan kamus awal.", href: "/pengaturan", action: "Pilih" },
  { key: "rules", title: "Periksa aturan harga", note: "Sesuaikan batas diskon dan margin, lalu simpan.", href: "/pengaturan#aturan", action: "Periksa" },
  { key: "products", title: "Import produk", note: "Katalog dan harga dari file CSV.", href: "/produk", action: "Import" },
  { key: "team", title: "Undang tim", note: "Buat link undangan untuk sales dan manajer.", href: "/tim", action: "Undang" },
  { key: "customers", title: "Import pelanggan", note: "Setiap pelanggan bisa dipasangkan ke email sales.", href: "/pelanggan", action: "Import" },
];

/** Daftar langkah persiapan di beranda owner. Hilang sendiri setelah semua langkah selesai. */
export default function Onboarding({ steps, onClose }: { steps: Steps; onClose: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const done = STEPS.filter((s) => steps[s.key]).length;
  const next = STEPS.find((s) => !steps[s.key])?.key;

  async function close() {
    setBusy(true);
    try {
      await api("/api/onboarding/close", "POST");
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">Siapkan ruang kerja</h2>
          <p className="mt-1 text-sm text-slate-500">{done} dari {STEPS.length} langkah selesai</p>
        </div>
        <button onClick={close} disabled={busy} className={BUTTON_GHOST}>Sembunyikan</button>
      </div>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      <ol className="mt-3 divide-y divide-slate-100">
        {STEPS.map((s, i) => (
          <li key={s.key} className="flex items-center gap-3 py-3 last:pb-0">
            <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-semibold ${steps[s.key] ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-600"}`}>
              {steps[s.key] ? (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={3} className="h-3.5 w-3.5" role="img" aria-label="Selesai"><path d="M5 12.5l4.5 4.5L19 7.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
              ) : i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <p className={`text-sm font-medium ${steps[s.key] ? "text-slate-500" : ""}`}>{s.title}</p>
              {!steps[s.key] && <p className="text-xs text-slate-500">{s.note}</p>}
            </div>
            {!steps[s.key] && (
              <Link href={s.href} className={`rounded-xl px-3.5 py-2 text-sm font-medium transition ${s.key === next ? "bg-brand-700 text-white hover:bg-brand-800" : "border border-slate-200 hover:bg-slate-50"}`}>{s.action}</Link>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
