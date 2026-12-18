"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useFieldErrors } from "@/components/FormErrors";
import { Alert, AuthCard, BUTTON, Field } from "@/components/ui";
import { api, type Me } from "@/lib/api";
import { Busy } from "@/components/Loading";

export default function SignupPage() {
  const router = useRouter();
  const { errors, validate, clear } = useFieldErrors();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const mismatch = form.get("password") !== form.get("confirm") && "Konfirmasi password tidak sama.";
    if (!validate(event.currentTarget, { confirm: mismatch })) return;
    setBusy(true);
    try {
      await api<Me>("/api/auth/signup", "POST", {
        company: form.get("company"),
        name: form.get("name"),
        email: form.get("email"),
        password: form.get("password"),
      });
      router.replace("/");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Daftarkan perusahaan"
      subtitle="Buat ruang kerja untuk tim sales Anda. Anda menjadi owner dan bisa mengundang tim setelahnya."
      footer={<>Sudah punya akun? <Link href="/masuk" className="font-medium text-brand-700 hover:underline">Masuk</Link></>}
    >
      <form noValidate onSubmit={submit} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Nama perusahaan" name="company" required minLength={2} maxLength={80} error={errors.company} onChange={() => clear("company")} />
        <Field label="Nama Anda" name="name" autoComplete="name" required minLength={2} maxLength={80} error={errors.name} onChange={() => clear("name")} />
        <Field label="Email" name="email" type="email" autoComplete="email" required error={errors.email} onChange={() => clear("email")} />
        <Field label="Password" name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={72} error={errors.password} onChange={() => clear("password")} />
        <Field label="Konfirmasi password" name="confirm" type="password" autoComplete="new-password" required error={errors.confirm} onChange={() => clear("confirm")} />
        <button className={`${BUTTON} w-full`} disabled={busy}>{busy ? <Busy>Membuat ruang kerja…</Busy> : "Daftar"}</button>
      </form>
    </AuthCard>
  );
}
