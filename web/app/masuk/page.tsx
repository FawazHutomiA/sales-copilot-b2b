"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useFieldErrors } from "@/components/FormErrors";
import { Alert, AuthCard, BUTTON, Field } from "@/components/ui";
import { api, type Me } from "@/lib/api";
import { Busy } from "@/components/Loading";

/** Tujuan setelah login. Hanya halaman izin OAuth, supaya link masuk tidak bisa mengalihkan ke situs lain. */
function nextPath() {
  const next = new URLSearchParams(window.location.search).get("lanjut") ?? "";
  return next.startsWith("/otorisasi?") ? next : "/";
}

export default function LoginPage() {
  const router = useRouter();
  const { errors, validate, clear } = useFieldErrors();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!validate(event.currentTarget)) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    try {
      await api<Me>("/api/auth/login", "POST", { email: form.get("email"), password: form.get("password") });
      router.replace(nextPath());
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Masuk"
      subtitle="Masuk ke ruang kerja perusahaan Anda."
      footer={<>Belum punya akun perusahaan? <Link href="/daftar" className="font-medium text-brand-700 hover:underline">Daftar gratis</Link></>}
    >
      <form noValidate onSubmit={submit} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Email" name="email" type="email" autoComplete="email" required error={errors.email} onChange={() => clear("email")} />
        <Field label="Password" name="password" type="password" autoComplete="current-password" required error={errors.password} onChange={() => clear("password")} />
        <button className={`${BUTTON} w-full`} disabled={busy}>{busy ? <Busy>Memproses…</Busy> : "Masuk"}</button>
      </form>
    </AuthCard>
  );
}
