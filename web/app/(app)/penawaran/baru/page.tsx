"use client";

import QuoteEditor from "@/components/QuoteEditor";

export default function NewQuotePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Penawaran baru</h1>
        <p className="mt-1 text-sm text-slate-500">Harga tingkat, diskon, dan batas margin dihitung otomatis sesuai aturan perusahaan.</p>
      </div>
      <QuoteEditor />
    </div>
  );
}
