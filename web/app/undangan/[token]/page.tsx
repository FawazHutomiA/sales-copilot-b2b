"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { useFieldErrors } from "@/components/FormErrors";
import { Alert, AuthCard, BUTTON, Field } from "@/components/ui";
import { api, ROLE_LABEL, type Me, type Role } from "@/lib/api";
import { Busy, Spinner } from "@/components/Loading";

type Invite = { tenant_name: string; role: Role };

export default function InvitePage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const { errors, validate, clear } = useFieldErrors();
  const [invite, setInvite] = useState<Invite | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Invite>(`/api/invites/${encodeURIComponent(token)}`)
      .then(setInvite)
      .catch((e) => setLoadError((e as Error).message));
  }, [token]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const mismatch = form.get("password") !== form.get("confirm") && "Konfirmasi password tidak sama.";
    if (!validate(event.currentTarget, { confirm: mismatch })) return;
    setBusy(true);
    try {
      await api<Me>(`/api/invites/${encodeURIComponent(token)}/accept`, "POST", {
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

  if (loadError) {
    return (
      <AuthCard title="Undangan tidak berlaku" subtitle={loadError}
        footer={<Link href="/masuk" className="font-medium text-brand-700 hover:underline">Ke halaman masuk</Link>}>
        <p className="text-sm text-slate-500">Minta owner perusahaan Anda membuat link undangan baru.</p>
      </AuthCard>
    );
  }
  if (!invite) {
    return (
      <AuthCard title="Memeriksa undangan">
        <div className="flex items-center gap-3 py-6 text-sm text-slate-500" role="status">
          <Spinner size={22} className="text-brand-600" /> Sebentar, kami cek link undangan Anda…
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title={`Bergabung dengan ${invite.tenant_name}`}
      subtitle={<>Anda diundang sebagai <b>{ROLE_LABEL[invite.role]}</b>. Buat akun untuk mulai.</>}
    >
      <form noValidate onSubmit={submit} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Nama Anda" name="name" autoComplete="name" required minLength={2} maxLength={80} error={errors.name} onChange={() => clear("name")} />
        <Field label="Email" name="email" type="email" autoComplete="email" required error={errors.email} onChange={() => clear("email")} />
        <Field label="Password" name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={72} error={errors.password} onChange={() => clear("password")} />
        <Field label="Konfirmasi password" name="confirm" type="password" autoComplete="new-password" required error={errors.confirm} onChange={() => clear("confirm")} />
        <button className={`${BUTTON} w-full`} disabled={busy}>{busy ? <Busy>Memproses…</Busy> : "Buat akun dan bergabung"}</button>
      </form>
    </AuthCard>
  );
}
