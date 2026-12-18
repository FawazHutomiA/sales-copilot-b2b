"use client";

import { useCallback, useEffect, useState } from "react";
import ImportPanel from "@/components/ImportPanel";
import { useMe } from "@/components/Session";
import { Alert, INPUT } from "@/components/ui";
import { api, formatNumber, rupiah, type Product } from "@/lib/api";
import { TableSkeleton } from "@/components/Loading";

const TEMPLATE = `sku;nama;kategori;satuan;isi;harga_pokok;harga_dasar;stok
SMN-50;Semen Portland 50 kg;Semen;sak;50 kg;58000;65000;120
CAT-5;Cat Tembok Putih 5 kg;Cat;galon;5 kg;98000;115000;40
`;

const COLUMNS = [
  { name: "sku", note: "kode unik produk", required: true },
  { name: "nama", note: "nama produk", required: true },
  { name: "kategori", note: "dibuat otomatis jika belum ada", required: true },
  { name: "satuan", note: "sak, dus, pcs, galon, …", required: true },
  { name: "isi", note: "isi per satuan, mis. 40 pcs" },
  { name: "harga_pokok", note: "rupiah bulat, mis. 58000", required: true },
  { name: "harga_dasar", note: "harga jual eceran, ≥ harga_pokok", required: true },
  { name: "stok", note: "angka bulat, kosong = 0" },
];

export default function ProductsPage() {
  const me = useMe();
  const canManage = me.permissions.includes("manage_catalog");
  const [products, setProducts] = useState<Product[] | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<{ products: Product[] }>("/api/products").then((d) => setProducts(d.products)).catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  const q = query.trim().toLowerCase();
  const shown = (products ?? []).filter((p) => !q || [p.sku, p.name, p.category].some((v) => v.toLowerCase().includes(q)));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Produk</h1>
        <p className="mt-1 text-sm text-slate-500">Katalog dan harga dasar {me.tenant.name}.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      {canManage && (
        <ImportPanel title="Import produk dari CSV" endpoint="/api/products/import" template={TEMPLATE}
          templateName="contoh-produk.csv" columns={COLUMNS} onDone={load} />
      )}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="border-b border-slate-100 p-3">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cari SKU, nama, atau kategori"
            aria-label="Cari produk" className={`${INPUT} max-w-sm`} />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">SKU</th>
                <th className="px-4 py-3 font-medium">Produk</th>
                <th className="px-4 py-3 font-medium">Kategori</th>
                <th className="px-4 py-3 font-medium">Satuan</th>
                {canManage && <th className="px-4 py-3 text-right font-medium">Harga pokok</th>}
                <th className="px-4 py-3 text-right font-medium">Harga dasar</th>
                <th className="px-4 py-3 text-right font-medium">Stok</th>
              </tr>
            </thead>
            <tbody>
              {!products && <TableSkeleton cols={canManage ? 7 : 6} />}
              {products && shown.length === 0 && (
                <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                  {products.length === 0 ? (canManage ? "Belum ada produk. Import dari CSV di atas." : "Belum ada produk.") : "Tidak ada produk yang cocok."}
                </td></tr>
              )}
              {shown.map((p) => (
                <tr key={p.id} className="border-t border-slate-100">
                  <td className="px-4 py-2.5 font-mono text-xs">{p.sku}</td>
                  <td className="px-4 py-2.5 font-medium">{p.name}</td>
                  <td className="px-4 py-2.5 text-slate-600">{p.category}</td>
                  <td className="px-4 py-2.5 text-slate-600">{p.unit}{p.unit_content && ` · ${p.unit_content}`}</td>
                  {canManage && <td className="px-4 py-2.5 text-right tabular-nums text-slate-600">{p.cost_price != null ? rupiah(p.cost_price) : "–"}</td>}
                  <td className="px-4 py-2.5 text-right tabular-nums">{rupiah(p.base_price)}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{formatNumber(p.stock)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
