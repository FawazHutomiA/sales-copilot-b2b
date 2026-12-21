"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";

const TABS = [
  { href: "/pengaturan", label: "Aturan dan kamus" },
  { href: "/pengaturan/pemakaian", label: "Paket dan pemakaian" },
];

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const me = useMe();
  const pathname = usePathname();
  if (!me.permissions.includes("manage_settings")) return <Alert>Pengaturan hanya untuk owner.</Alert>;
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Pengaturan</h1>
          <p className="mt-1 text-sm text-slate-500">{me.tenant.name}</p>
        </div>
        <nav className="inline-flex rounded-xl border border-slate-200 bg-white p-1" aria-label="Bagian pengaturan">
          {TABS.map((t) => (
            <Link key={t.href} href={t.href} aria-current={pathname === t.href ? "page" : undefined}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${pathname === t.href ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:text-ink"}`}>
              {t.label}
            </Link>
          ))}
        </nav>
      </div>
      {children}
    </div>
  );
}
