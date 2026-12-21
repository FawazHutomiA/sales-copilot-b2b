"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, ROLE_LABEL, type Me } from "@/lib/api";
import { BUTTON_GHOST, Logo } from "./ui";
import { ScreenLoader } from "./Loading";

const SessionContext = createContext<Me | null>(null);

/** Akun yang sedang masuk. Hanya dipakai di bawah <AppShell>, jadi selalu terisi. */
export function useMe(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useMe dipakai di luar AppShell");
  return me;
}

const NAV = [
  { href: "/", label: "Beranda", permission: null },
  { href: "/asisten", label: "Asisten", permission: "quote" },
  { href: "/penawaran", label: "Penawaran", permission: "quote" },
  { href: "/produk", label: "Produk", permission: null },
  { href: "/pelanggan", label: "Pelanggan", permission: null },
  { href: "/tim", label: "Tim", permission: "view_team" },
];

/** Kerangka halaman setelah login: memuat sesi, navigasi per peran, dan tombol keluar. */
export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Me>("/api/me")
      .then(setMe)
      .catch((e: ApiError) => (e.status === 401 ? router.replace("/masuk") : setError(e.message)));
  }, [router]);

  async function logout() {
    await api("/api/auth/logout", "POST").catch(() => null);
    router.replace("/masuk");
  }

  if (error) return <p className="p-8 text-sm text-red-600">{error}</p>;
  if (!me) return <ScreenLoader />;

  const links = NAV.filter((n) => !n.permission || me.permissions.includes(n.permission));
  return (
    <SessionContext.Provider value={me}>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <Logo />
          <nav className="flex gap-1">
            {links.map((n) => (
              <Link key={n.href} href={n.href}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${(n.href === "/" ? pathname === "/" : pathname.startsWith(n.href)) ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-50"}`}>
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <div className="text-right leading-tight">
              <p className="text-sm font-medium">{me.name}</p>
              <p className="text-xs text-slate-500">{ROLE_LABEL[me.role]} · {me.tenant.name}</p>
            </div>
            <button onClick={logout} className={BUTTON_GHOST}>Keluar</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
    </SessionContext.Provider>
  );
}
