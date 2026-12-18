"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { NumberField, Tooltip } from "./Controls";
import { FieldError, useFieldErrors } from "./FormErrors";
import { Busy, Skeleton, Spinner } from "./Loading";
import Select from "./Select";
import { useMe } from "./Session";
import { Alert, BUTTON, BUTTON_GHOST, INPUT } from "./ui";
import { CheckBadge } from "./QuoteBits";
import { api, formatPct, rupiah, type Customer, type Preview, type Product, type Quote } from "@/lib/api";

type Line = { key: number; product_id: string; qty: string; discount: string };

let nextKey = 1;
const emptyLine = (): Line => ({ key: nextKey++, product_id: "", qty: "1", discount: "0" });

function payload(customer: string, lines: Line[], note: string) {
  return {
    customer_id: customer ? Number(customer) : null,
    lines: lines.map((l) => ({ product_id: Number(l.product_id), qty: Number(l.qty), discount_pct: Number(l.discount || 0) })),
    note,
  };
}

const complete = (l: Line) =>
  l.product_id !== "" && Number.isInteger(Number(l.qty)) && Number(l.qty) >= 1 && Number(l.discount || 0) >= 0 && Number(l.discount || 0) <= 100;

/** Formulir membuat atau mengubah draf penawaran, dengan hitungan harga langsung dari server. */
export default function QuoteEditor({ quote }: { quote?: Quote }) {
  const me = useMe();
  const router = useRouter();
  const showCost = me.permissions.includes("manage_catalog");
  const { errors, validate, clear } = useFieldErrors();
  const [customers, setCustomers] = useState<Customer[] | null>(null);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [customer, setCustomer] = useState(quote ? String(quote.customer.id) : "");
  const [lines, setLines] = useState<Line[]>(
    quote ? quote.lines.map((l) => ({ key: nextKey++, product_id: String(l.product_id), qty: String(l.qty), discount: String(l.extra_discount_pct) })) : [emptyLine()],
  );
  const [note, setNote] = useState(quote?.note ?? "");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [pricing, setPricing] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef(0);

  useEffect(() => {
    Promise.all([api<{ customers: Customer[] }>("/api/customers"), api<{ products: Product[] }>("/api/products")])
      .then(([c, p]) => {
        setCustomers(c.customers);
        setProducts(p.products.filter((x) => x.active));
      })
      .catch((e) => setError((e as Error).message));
  }, []);

  // Hitung ulang harga setiap isi berubah (ditunda sebentar supaya tidak memanggil server tiap ketukan).
  useEffect(() => {
    const ready = customer !== "" && lines.length > 0 && lines.every(complete);
    const id = ++request.current;
    if (!ready) {
      setPreview(null);
      setPricing(false);
      return;
    }
    setPricing(true);
    const timer = setTimeout(() => {
      api<Preview>("/api/quotes/preview", "POST", payload(customer, lines, ""))
        .then((p) => id === request.current && setPreview(p))
        .catch(() => id === request.current && setPreview(null))
        .finally(() => id === request.current && setPricing(false));
    }, 350);
    return () => clearTimeout(timer);
  }, [customer, lines]);

  function change(key: number, field: keyof Omit<Line, "key">, value: string, index: number) {
    setLines((old) => old.map((l) => (l.key === key ? { ...l, [field]: value } : l)));
    clear(`${field}-${index}`);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!validate(event.currentTarget, { lines: lines.length === 0 && "Tambahkan minimal satu produk." })) return;
    setBusy(true);
    try {
      const body = payload(customer, lines, note);
      const saved = quote
        ? await api<Quote>(`/api/quotes/${quote.id}`, "PUT", body)
        : await api<Quote>("/api/quotes", "POST", body);
      router.push(`/penawaran/${saved.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  if (!customers || !products) return error ? <Alert>{error}</Alert> : <EditorSkeleton />;
  if (customers.length === 0 || products.length === 0) {
    return (
      <Alert>
        {customers.length === 0 ? "Belum ada pelanggan" : "Belum ada produk"} untuk dibuatkan penawaran.{" "}
        {showCost ? <>Import dulu di halaman <Link href={customers.length === 0 ? "/pelanggan" : "/produk"} className="font-medium underline">{customers.length === 0 ? "Pelanggan" : "Produk"}</Link>.</> : "Minta owner atau manajer mengimpor datanya."}
      </Alert>
    );
  }

  const productOptions = products.map((x) => ({
    value: String(x.id), label: x.name, hint: `${x.sku} · ${x.unit}${x.unit_content ? ` · ${x.unit_content}` : ""} · ${rupiah(x.base_price)}`,
  }));
  const priced = preview?.lines ?? [];
  const summary = preview?.summary;
  return (
    <form noValidate onSubmit={submit} className="space-y-6">
      {error && <Alert>{error}</Alert>}

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <div className="max-w-md space-y-1.5">
          <span className="text-sm font-medium">Pelanggan</span>
          <Select name="customer" required label="Pelanggan" placeholder="Pilih pelanggan" value={customer}
            invalid={!!errors.customer} searchable
            onChange={(v) => { setCustomer(v); clear("customer"); }}
            options={customers.map((c) => ({ value: String(c.id), label: c.name, hint: [c.type, c.city].filter(Boolean).join(" · ") }))} />
          <FieldError message={errors.customer} />
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] table-fixed text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-3 py-3 font-medium">Produk</th>
                <th className="w-40 px-3 py-3 font-medium">Jumlah</th>
                <th className="w-32 px-3 py-3 font-medium">Diskon tambahan</th>
                <th className="w-32 px-3 py-3 font-medium">Tingkat</th>
                <th className="w-36 px-3 py-3 text-right font-medium">Harga satuan</th>
                <th className="w-36 px-3 py-3 text-right font-medium">Subtotal</th>
                <th className="w-14 px-3 py-3" />
              </tr>
            </thead>
            <tbody>
              {lines.map((line, i) => {
                const p = priced[i];
                return (
                  <tr key={line.key} className="border-t border-slate-100 align-top">
                    <td className="px-3 py-2.5">
                      <Select name={`product_id-${i}`} required label="Produk" placeholder="Pilih produk" value={line.product_id}
                        invalid={!!errors[`product_id-${i}`]} searchable options={productOptions}
                        onChange={(v) => change(line.key, "product_id", v, i)} />
                      <FieldError message={errors[`product_id-${i}`]} className="mt-1" />
                      {p && p.status !== "ok" && <div className="mt-1.5"><CheckBadge status={p.status} reason={p.reason} approver={me.role !== "sales"} /></div>}
                    </td>
                    <td className="px-3 py-2.5">
                      <NumberField name={`qty-${i}`} required min={1} max={1000000} step={1} data-label="Jumlah" aria-label="Jumlah"
                        stepper value={line.qty} onValue={(v) => change(line.key, "qty", v, i)} invalid={!!errors[`qty-${i}`]} />
                      <FieldError message={errors[`qty-${i}`]} className="mt-1" />
                    </td>
                    <td className="px-3 py-2.5">
                      <NumberField name={`discount-${i}`} min={0} max={100} step={0.01} data-label="Diskon" aria-label="Diskon tambahan"
                        suffix="%" value={line.discount} onValue={(v) => change(line.key, "discount", v, i)} invalid={!!errors[`discount-${i}`]} />
                      <FieldError message={errors[`discount-${i}`]} className="mt-1" />
                    </td>
                    <td className="px-3 py-2.5 pt-5 text-slate-600">
                      {p ? <>{p.tier_name ?? "–"}{p.tier_discount_pct > 0 && <span className="text-slate-400"> −{formatPct(p.tier_discount_pct)}%</span>}</> : "–"}
                    </td>
                    <td className="px-3 py-2.5 pt-5 text-right tabular-nums">
                      {p ? rupiah(p.unit_price) : "–"}
                      {p && p.unit_price !== p.base_price && <div className="text-xs text-slate-400 line-through">{rupiah(p.base_price)}</div>}
                      {showCost && p?.margin_pct != null && <div className="text-xs text-slate-500">margin {formatPct(p.margin_pct)}%</div>}
                    </td>
                    <td className="px-3 py-2.5 pt-5 text-right font-medium tabular-nums">{p ? rupiah(p.line_total) : "–"}</td>
                    <td className="px-3 py-2.5 pt-4">
                      <Tooltip text="Hapus baris">
                        <button type="button" aria-label="Hapus baris"
                          onClick={() => setLines((old) => old.filter((l) => l.key !== line.key))}
                          className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 hover:bg-red-50 hover:text-red-600">
                          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} className="h-4 w-4" aria-hidden>
                            <path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.5h9.4L17.5 7" strokeLinecap="round" strokeLinejoin="round" />
                          </svg>
                        </button>
                      </Tooltip>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 p-3">
          <div>
            <button type="button" onClick={() => setLines((old) => [...old, emptyLine()])} className={BUTTON_GHOST}>+ Tambah produk</button>
            <FieldError message={errors.lines} className="mt-1" />
          </div>
          {pricing && (
            <span role="status" className="flex items-center gap-2 text-xs font-medium text-brand-700">
              <Spinner size={14} /> Menghitung harga…
            </span>
          )}
          {summary && (
            <dl className="min-w-64 space-y-1 text-sm">
              <div className="flex justify-between gap-6"><dt className="text-slate-500">Harga dasar</dt><dd className="tabular-nums">{rupiah(summary.gross_total)}</dd></div>
              <div className="flex justify-between gap-6"><dt className="text-slate-500">Potongan</dt><dd className="tabular-nums">−{rupiah(summary.discount_total)}</dd></div>
              <div className="flex justify-between gap-6 text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupiah(summary.total)}</dd></div>
              {showCost && summary.margin_pct != null && <div className="flex justify-between gap-6 text-xs text-slate-500"><dt>Margin</dt><dd>{formatPct(summary.margin_pct)}%</dd></div>}
            </dl>
          )}
        </div>
      </section>

      {preview?.needs_approval && (
        <Alert tone="success">Ada diskon di atas batas sales. Draf bisa disimpan, dan nanti perlu persetujuan manajer sebelum dikirim.</Alert>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <label className="block space-y-1.5">
          <span className="text-sm font-medium">Catatan <span className="font-normal text-slate-400">(opsional)</span></span>
          <textarea name="note" maxLength={1000} rows={3} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Mis. syarat pembayaran atau jadwal kirim" className={`${INPUT} resize-none`} />
        </label>
      </section>

      <div className="flex gap-3">
        <button className={BUTTON} disabled={busy}>{busy ? <Busy>Menyimpan…</Busy> : quote ? "Simpan perubahan" : "Simpan draf"}</button>
        <Link href={quote ? `/penawaran/${quote.id}` : "/penawaran"} className={BUTTON_GHOST}>Batal</Link>
      </div>
    </form>
  );
}

function EditorSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Memuat formulir">
      <div className="space-y-2 rounded-2xl border border-slate-200 bg-white p-5">
        <Skeleton className="h-3.5 w-20" />
        <Skeleton className="h-10 w-full max-w-md" />
      </div>
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
      </div>
    </div>
  );
}
