"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, formatDate, formatNumber, type Quota } from "@/lib/api";
import { useMe } from "./Session";

/** Sisa pesan bulan ini di bawah kolom chat. `refresh` berubah setiap ada jawaban baru. */
export function QuotaNote({ refresh }: { refresh: unknown }) {
  const me = useMe();
  const [quota, setQuota] = useState<Quota | null>(null);
  useEffect(() => {
    api<Quota>("/api/quota").then(setQuota).catch(() => null);
  }, [refresh]);
  if (!quota) return null;
  const left = Math.max(quota.limit - quota.used, 0);
  const low = left <= quota.limit * 0.2;
  const text = left ? `Sisa ${formatNumber(left)} dari ${formatNumber(quota.limit)} pesan bulan ini` : `Kuota habis, terisi lagi ${formatDate(quota.resets_on)}`;
  const className = `shrink-0 tabular-nums ${low ? "font-medium text-amber-700" : ""}`;
  return me.permissions.includes("manage_settings")
    ? <Link href="/pengaturan/pemakaian" className={`${className} hover:underline`}>{text}</Link>
    : <span className={className}>{text}</span>;
}
