"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import QuoteEditor from "@/components/QuoteEditor";
import { Alert } from "@/components/ui";
import { api, type Quote } from "@/lib/api";
import { PageSkeleton } from "@/components/Loading";

export default function EditQuotePage() {
  const { id } = useParams<{ id: string }>();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Quote>(`/api/quotes/${encodeURIComponent(id)}`).then(setQuote).catch((e) => setError((e as Error).message));
  }, [id]);

  if (error) return <Alert>{error}</Alert>;
  if (!quote) return <PageSkeleton />;
  if (!quote.can_edit) return <Alert>Penawaran {quote.number} tidak bisa diubah lagi.</Alert>;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Ubah {quote.number}</h1>
        <p className="mt-1 text-sm text-slate-500">Harga dihitung ulang dari harga produk saat ini.</p>
      </div>
      <QuoteEditor quote={quote} />
    </div>
  );
}
