"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";
import { api, type Overview } from "@/lib/api";
import { Skeleton } from "@/components/Loading";
import Onboarding from "@/components/Onboarding";

const number = new Intl.NumberFormat("id-ID");

export default function HomePage() {
  const me = useMe();
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Overview>("/api/overview").then(setData).catch((e) => setError((e as Error).message));
  }, []);

  const stats = data
    ? [
        ["Produk", data.counts.products],
        ["Pelanggan", data.counts.customers],
        ["Wilayah", data.counts.regions],
        ["Faktur 12 bulan", data.counts.invoices],
        ["Anggota tim", data.counts.members],
      ]
    : [];

  return (
    <div className="space-y-8">
      <div>
        <p className="text-sm text-slate-500">{me.tenant.name} · paket {me.tenant.plan === "pro" ? "Pro" : "Free"}</p>
        <h1 className="mt-1 text-2xl font-semibold">Halo, {me.name.split(" ")[0]}</h1>
      </div>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <OverviewSkeleton />}
      {data && (
        <>
          <section className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {stats.map(([label, value]) => (
              <div key={label} className="rounded-2xl border border-slate-200 bg-white p-4">
                <p className="text-xs font-medium text-slate-500">{label}</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums">{number.format(Number(value))}</p>
              </div>
            ))}
          </section>
          {data.onboarding && (
            <Onboarding steps={data.onboarding} onClose={() => setData({ ...data, onboarding: null })} />
          )}
          {data.counts.products === 0 && !data.onboarding && (
            <Alert tone="success">
              Ruang kerja Anda masih kosong.{" "}
              {me.permissions.includes("manage_catalog")
                ? <>Mulai dengan import <Link href="/produk" className="font-medium underline">produk</Link> dan <Link href="/pelanggan" className="font-medium underline">pelanggan</Link> dari CSV, lalu buat penawaran pertama.</>
                : "Minta owner atau manajer mengimpor produk dan pelanggan."}
            </Alert>
          )}
          <section className="grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <Heading title="Aturan diskon" editable={me.permissions.includes("manage_settings")} />
              {data.settings && (
                <dl className="mt-3 space-y-2 text-sm">
                  <Row label="Sales boleh langsung" value={`≤ ${data.settings.sales_discount_max}%`} />
                  <Row label="Perlu persetujuan manajer" value={`> ${data.settings.sales_discount_max}% s.d. ${data.settings.manager_discount_max}%`} />
                  <Row label="Ditolak sistem" value={`> ${data.settings.manager_discount_max}% atau margin < ${data.settings.min_margin_pct}%`} />
                  <Row label="Masa berlaku penawaran" value={`${data.settings.quote_valid_days} hari`} />
                </dl>
              )}
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <Heading title="Tingkat harga" editable={me.permissions.includes("manage_settings")} />
              <table className="mt-3 w-full text-sm">
                <thead className="text-left text-xs text-slate-500">
                  <tr><th className="pb-2 font-medium">Tingkat</th><th className="pb-2 font-medium">Mulai jumlah</th><th className="pb-2 text-right font-medium">Potongan</th></tr>
                </thead>
                <tbody>
                  {data.price_tiers.map((t) => (
                    <tr key={t.name} className="border-t border-slate-100">
                      <td className="py-2">{t.name}</td>
                      <td className="py-2 tabular-nums">{t.min_qty}+</td>
                      <td className="py-2 text-right tabular-nums">{t.discount_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function Heading({ title, editable }: { title: string; editable: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h2 className="font-semibold">{title}</h2>
      {editable && <Link href="/pengaturan" className="text-sm font-medium text-brand-700 hover:underline">Ubah</Link>}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-slate-500">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="space-y-8" role="status" aria-label="Memuat ringkasan">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {Array.from({ length: 5 }, (_, i) => (
          <div key={i} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-7 w-12" />
          </div>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {[0, 1].map((i) => (
          <div key={i} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
            <Skeleton className="h-4 w-32" />
            {[0, 1, 2, 3].map((j) => <Skeleton key={j} className="h-3.5 w-full" />)}
          </div>
        ))}
      </div>
    </div>
  );
}
