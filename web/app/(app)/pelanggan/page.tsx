"use client";

import { useCallback, useEffect, useState } from "react";
import ImportPanel from "@/components/ImportPanel";
import { useMe } from "@/components/Session";
import { Alert, INPUT } from "@/components/ui";
import { api, type Customer } from "@/lib/api";
import { TableSkeleton } from "@/components/Loading";

const TEMPLATE = `nama;tipe;kota;wilayah;email_sales
TB Sumber Rejeki;toko bangunan;Bekasi;Jabodetabek;
CV Karya Beton;kontraktor;Bogor;Jabodetabek;
`;

const COLUMNS = [
  { name: "nama", note: "nama pelanggan", required: true },
  { name: "tipe", note: "toko, minimarket, kontraktor, …", required: true },
  { name: "kota", note: "nama + kota menjadi kunci pembaruan" },
  { name: "wilayah", note: "dibuat otomatis jika belum ada", required: true },
  { name: "email_sales", note: "email anggota tim; kosong = Anda" },
];

export default function CustomersPage() {
  const me = useMe();
  const canManage = me.permissions.includes("manage_catalog");
  const [customers, setCustomers] = useState<Customer[] | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<{ customers: Customer[] }>("/api/customers").then((d) => setCustomers(d.customers)).catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  const q = query.trim().toLowerCase();
  const shown = (customers ?? []).filter((c) => !q || [c.name, c.city, c.region, c.type].some((v) => v.toLowerCase().includes(q)));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Pelanggan</h1>
        <p className="mt-1 text-sm text-slate-500">
          {me.role === "sales" ? "Pelanggan yang Anda pegang." : `Semua pelanggan ${me.tenant.name}.`}
        </p>
      </div>
      {error && <Alert>{error}</Alert>}
      {canManage && (
        <ImportPanel title="Import pelanggan dari CSV" endpoint="/api/customers/import" template={TEMPLATE}
          templateName="contoh-pelanggan.csv" columns={COLUMNS} onDone={load} />
      )}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="border-b border-slate-100 p-3">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cari nama, kota, atau wilayah"
            aria-label="Cari pelanggan" className={`${INPUT} max-w-sm`} />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Nama</th>
                <th className="px-4 py-3 font-medium">Tipe</th>
                <th className="px-4 py-3 font-medium">Kota</th>
                <th className="px-4 py-3 font-medium">Wilayah</th>
                <th className="px-4 py-3 font-medium">Sales</th>
              </tr>
            </thead>
            <tbody>
              {!customers && <TableSkeleton cols={5} />}
              {customers && shown.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                  {customers.length === 0 ? (canManage ? "Belum ada pelanggan. Import dari CSV di atas." : "Belum ada pelanggan untuk Anda.") : "Tidak ada pelanggan yang cocok."}
                </td></tr>
              )}
              {shown.map((c) => (
                <tr key={c.id} className="border-t border-slate-100">
                  <td className="px-4 py-2.5 font-medium">{c.name}</td>
                  <td className="px-4 py-2.5 text-slate-600">{c.type}</td>
                  <td className="px-4 py-2.5 text-slate-600">{c.city || "–"}</td>
                  <td className="px-4 py-2.5 text-slate-600">{c.region}</td>
                  <td className="px-4 py-2.5 text-slate-600">{c.sales_name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
