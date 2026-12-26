"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, AuthCard, BUTTON, BUTTON_GHOST } from "@/components/ui";
import { Busy, ScreenLoader } from "@/components/Loading";
import { api, ROLE_LABEL, type ApiError, type Me } from "@/lib/api";

type Info = { client_name: string; redirect_host: string; local: boolean; user: Me };

/** Halaman izin OAuth: pengguna yang sudah login mengizinkan Claude memakai data Tom Niaga. */
export default function AuthorizePage() {
  const router = useRouter();
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"" | "approve" | "deny" | "switch">("");

  useEffect(() => {
    const search = window.location.search;
    api<Info>(`/api/oauth/request${search}`)
      .then(setInfo)
      .catch((e: ApiError) => {
        if (e.status === 401) router.replace(`/masuk?lanjut=${encodeURIComponent(`/otorisasi${search}`)}`);
        else setError(e.message);
      });
  }, [router]);

  async function decide(approve: boolean) {
    setError("");
    setBusy(approve ? "approve" : "deny");
    try {
      const params = Object.fromEntries(new URLSearchParams(window.location.search));
      const { redirect } = await api<{ redirect: string }>("/api/oauth/decision", "POST", { params, approve });
      window.location.assign(redirect);
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
    }
  }

  async function switchAccount() {
    setBusy("switch");
    await api("/api/auth/logout", "POST").catch(() => null);
    router.replace(`/masuk?lanjut=${encodeURIComponent(`/otorisasi${window.location.search}`)}`);
  }

  if (!info && !error) return <ScreenLoader />;
  if (!info) {
    return (
      <AuthCard title="Koneksi tidak bisa dilanjutkan" subtitle="Tidak ada akses yang diberikan.">
        <Alert>{error}</Alert>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={`Izinkan ${info.client_name}?`}
      subtitle={<>Aplikasi ini ingin terhubung ke data <b className="font-medium text-ink">{info.user.tenant.name}</b>.</>}
      footer={<>Izin bisa dicabut kapan saja di menu Akses MCP.</>}>
      <div className="space-y-5 text-sm">
        {error && <Alert>{error}</Alert>}
        <div className="flex items-center justify-between gap-3 rounded-xl bg-slate-50 px-3.5 py-2.5">
          <div className="min-w-0">
            <p className="truncate font-medium">{info.user.name}</p>
            <p className="truncate text-xs text-slate-500">{ROLE_LABEL[info.user.role]} · {info.user.email}</p>
          </div>
          <button onClick={switchAccount} disabled={!!busy} className="shrink-0 text-sm font-medium text-brand-700 hover:underline">Ganti akun</button>
        </div>
        <div>
          <p className="font-medium">Yang bisa dilakukan</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-600">
            <li>Membaca produk, pelanggan, dan penawaran sesuai peran Anda</li>
            {info.user.permissions.includes("analytics") && <li>Membaca data dan analitik penjualan, termasuk harga pokok dan margin</li>}
            <li>Menghitung harga dan menyimpan draf penawaran</li>
          </ul>
        </div>
        <div>
          <p className="font-medium">Yang tidak bisa dilakukan</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-600">
            <li>Mengajukan atau menyetujui diskon</li>
            <li>Mengubah aturan, tim, atau katalog</li>
            {!info.user.permissions.includes("analytics") && <li>Melihat harga pokok dan margin</li>}
          </ul>
        </div>
        <p className="text-slate-600">
          Setelah diizinkan, Anda diarahkan ke <b className="break-all font-medium text-ink">{info.redirect_host}</b>.
        </p>
        {info.local && (
          <p className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-amber-900">
            Aplikasi ini berjalan di komputer Anda sendiri. Lanjutkan hanya jika Anda yang baru saja memulai koneksi ini.
          </p>
        )}
        <div className="flex gap-3">
          <button onClick={() => decide(false)} disabled={!!busy} className={`${BUTTON_GHOST} flex-1`}>
            {busy === "deny" ? <Busy>Membatalkan…</Busy> : "Tolak"}
          </button>
          <button onClick={() => decide(true)} disabled={!!busy} className={`${BUTTON} flex-1`}>
            {busy === "approve" ? <Busy>Menghubungkan…</Busy> : "Izinkan"}
          </button>
        </div>
      </div>
    </AuthCard>
  );
}
