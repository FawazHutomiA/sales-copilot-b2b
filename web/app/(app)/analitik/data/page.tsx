"use client";

import { useRouter } from "next/navigation";
import ImportPanel from "@/components/ImportPanel";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";

const INVOICE_TEMPLATE = `nomor_faktur;tanggal;pelanggan;kota;email_sales;sku;jumlah;harga_satuan;diskon_persen
FJ-2611-001;2026-11-03;TB Sinar Abadi;Bekasi;;SMN-50;100;64000;5
FJ-2611-001;2026-11-03;TB Sinar Abadi;Bekasi;;CAT-5;10;45600;0
FJ-2611-002;05/11/2026;Toko Makmur;Bogor;rina@perusahaan.id;SMN-50;20;64000;
`;

const INVOICE_COLUMNS = [
  { name: "nomor_faktur", note: "baris dengan nomor sama = satu faktur; nomor yang sudah ada diganti", required: true },
  { name: "tanggal", note: "2026-11-03 atau 03/11/2026", required: true },
  { name: "pelanggan", note: "nama persis seperti di daftar pelanggan", required: true },
  { name: "kota", note: "isi jika ada pelanggan bernama sama" },
  { name: "email_sales", note: "kosong = sales pemegang pelanggan" },
  { name: "sku", note: "harus ada di katalog", required: true },
  { name: "jumlah", note: "bilangan bulat", required: true },
  { name: "harga_satuan", note: "rupiah sebelum diskon", required: true },
  { name: "diskon_persen", note: "0–100, kosong = 0" },
];

const TARGET_TEMPLATE = `bulan;email_sales;target
2026-12;rina@perusahaan.id;150000000
2026-12;budi@perusahaan.id;120000000
`;

const TARGET_COLUMNS = [
  { name: "bulan", note: "2026-12 atau 12/2026", required: true },
  { name: "email_sales", note: "anggota tim yang aktif", required: true },
  { name: "target", note: "rupiah; bulan dan sales yang sama diperbarui", required: true },
];

export default function SalesDataPage() {
  const me = useMe();
  const router = useRouter();
  if (!me.permissions.includes("manage_catalog")) return <Alert>Import data hanya untuk owner dan manajer.</Alert>;
  return (
    <div className="space-y-5">
      <p className="max-w-3xl text-sm text-slate-500">
        Analitik membaca faktur penjualan dari sistem kasir atau akuntansi Anda. Ekspor ke CSV lalu import di sini.
        Harga pokok per baris diambil dari katalog saat import, untuk menghitung margin.
      </p>
      <ImportPanel title="Import faktur penjualan" endpoint="/api/invoices/import" template={INVOICE_TEMPLATE}
        templateName="contoh-faktur.csv" columns={INVOICE_COLUMNS} onDone={() => router.refresh()} />
      <ImportPanel title="Import target sales" endpoint="/api/targets/import" template={TARGET_TEMPLATE}
        templateName="contoh-target.csv" columns={TARGET_COLUMNS} onDone={() => router.refresh()} />
    </div>
  );
}
