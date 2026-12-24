"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, ROLE_LABEL, type Me } from "@/lib/api";
import { BUTTON_GHOST, Logo } from "./ui";
import { ScreenLoader } from "./Loading";

const SessionContext = createContext<Me | null>(null);
const ReloadContext = createContext<() => void>(() => {});

/** Akun yang sedang masuk. Hanya dipakai di bawah <AppShell>, jadi selalu terisi. */
export function useMe(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useMe dipakai di luar AppShell");
  return me;
}

/** Muat ulang akun, mis. setelah nama perusahaan diganti. */
export function useReloadMe() {
  return useContext(ReloadContext);
}

const NAV = [
  { href: "/", label: "Beranda", permission: null },
  { href: "/asisten", label: "Asisten", permission: "quote" },
  { href: "/penawaran", label: "Penawaran", permission: "quote" },
  { href: "/persetujuan", label: "Persetujuan", permission: "approve" },
  { href: "/analitik", label: "Analitik", permission: "analytics" },
  { href: "/produk", label: "Produk", permission: null },
  { href: "/pelanggan", label: "Pelanggan", permission: null },
  { href: "/tim", label: "Tim", permission: "view_team" },
  { href: "/pengaturan", label: "Pengaturan", permission: "manage_settings" },
];

/** Kerangka halaman setelah login: memuat sesi, navigasi per peran, dan tombol keluar. */
export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(0);

  useEffect(() => {
    api<Me>("/api/me")
      .then(setMe)
      .catch((e: ApiError) => (e.status === 401 ? router.replace("/masuk") : setError(e.message)));
  }, [router]);

  const reload = useCallback(() => { api<Me>("/api/me").then(setMe).catch(() => null); }, []);

  // Jumlah antrian persetujuan; dimuat ulang setiap pindah halaman supaya angka di menu tetap segar.
  useEffect(() => {
    if (!me?.permissions.includes("approve")) return;
    api<{ count: number }>("/api/approvals/count").then((d) => setPending(d.count)).catch(() => null);
  }, [me, pathname]);

  async function logout() {
    await api("/api/auth/logout", "POST").catch(() => null);
    router.replace("/masuk");
  }

  if (error) return <p className="p-8 text-sm text-red-600">{error}</p>;
  if (!me) return <ScreenLoader />;

  const links = NAV.filter((n) => !n.permission || me.permissions.includes(n.permission));
  return (
    <SessionContext.Provider value={me}>
    <ReloadContext.Provider value={reload}>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <Logo />
          <nav className="flex flex-wrap gap-1">
            {links.map((n) => (
              <Link key={n.href} href={n.href}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${(n.href === "/" ? pathname === "/" : pathname.startsWith(n.href)) ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-50"}`}>
                {n.label}
                {n.href === "/persetujuan" && pending > 0 && (
                  <span className="ml-1.5 rounded-full bg-amber-500 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-white tabular-nums">{pending}</span>
                )}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <div className="text-right leading-tight">
              <p className="text-sm font-medium">{me.name}</p>
              <p className="text-xs text-slate-500">{ROLE_LABEL[me.role]} · {me.tenant.name}</p>
            </div>
            <Link href="/akses-mcp" title="Hubungkan Claude Desktop lewat MCP"
              className={`rounded-lg px-2.5 py-1.5 text-sm font-medium transition ${pathname.startsWith("/akses-mcp") ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-50"}`}>
              Akses MCP
            </Link>
            <button onClick={logout} className={BUTTON_GHOST}>Keluar</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
    </ReloadContext.Provider>
    </SessionContext.Provider>
  );
}
