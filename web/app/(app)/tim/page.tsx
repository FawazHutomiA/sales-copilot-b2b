"use client";

import { useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/Session";
import { Alert, BUTTON, BUTTON_GHOST, INPUT } from "@/components/ui";
import { api, ROLE_LABEL, type Member, type Role } from "@/lib/api";
import { TableSkeleton, Busy } from "@/components/Loading";
import Select from "@/components/Select";

type Invite = { token: string; role: Role; expires_in_days: number };

export default function TeamPage() {
  const me = useMe();
  const canManage = me.permissions.includes("manage_team");
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState("");
  const [role, setRole] = useState<Role>("sales");
  const [invite, setInvite] = useState<{ link: string; role: Role; days: number } | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    api<{ members: Member[] }>("/api/team")
      .then((d) => setMembers(d.members))
      .catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  async function createInvite() {
    setError("");
    setBusy("invite");
    try {
      const data = await api<Invite>("/api/team/invites", "POST", { role });
      setInvite({ link: `${window.location.origin}/undangan/${data.token}`, role: data.role, days: data.expires_in_days });
      setCopied(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function toggle(member: Member) {
    setError("");
    setBusy(member.id);
    try {
      await api(`/api/team/${member.id}`, "PATCH", { disabled: !member.disabled });
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function copy() {
    if (!invite) return;
    await navigator.clipboard.writeText(invite.link).catch(() => null);
    setCopied(true);
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Tim</h1>
        <p className="mt-1 text-sm text-slate-500">Anggota {me.tenant.name} dan perannya.</p>
      </div>
      {error && <Alert>{error}</Alert>}

      {canManage && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5">
          <h2 className="font-semibold">Undang anggota</h2>
          <p className="mt-1 text-sm text-slate-500">Buat link undangan sekali pakai, lalu kirim ke anggota tim lewat chat atau email.</p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Select label="Peran" hintInButton={false} value={role} onChange={(v) => setRole(v as Role)} className="w-44"
              options={[{ value: "sales", label: "Sales", hint: "Membuat penawaran untuk pelanggannya" }, { value: "manager", label: "Manajer", hint: "Menyetujui diskon, melihat semua data" }]} />
            <button onClick={createInvite} disabled={busy === "invite"} className={BUTTON}>{busy === "invite" ? <Busy>Membuat…</Busy> : "Buat link undangan"}</button>
          </div>
          {invite && (
            <div className="mt-4 space-y-2 rounded-xl bg-brand-50 p-3">
              <p className="text-sm text-brand-800">
                Link untuk <b>{ROLE_LABEL[invite.role]}</b>, berlaku {invite.days} hari dan hanya bisa dipakai sekali:
              </p>
              <div className="flex gap-2">
                <input readOnly value={invite.link} className={`${INPUT} font-mono text-xs`} onFocus={(e) => e.target.select()} aria-label="Link undangan" />
                <button onClick={copy} className={BUTTON_GHOST}>{copied ? "Tersalin" : "Salin"}</button>
              </div>
            </div>
          )}
        </section>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3 font-medium">Nama</th>
              <th className="px-4 py-3 font-medium">Peran</th>
              <th className="hidden px-4 py-3 font-medium sm:table-cell">Wilayah</th>
              <th className="px-4 py-3 font-medium">Status</th>
              {canManage && <th className="px-4 py-3" />}
            </tr>
          </thead>
          <tbody>
            {!members && <TableSkeleton cols={canManage ? 5 : 4} />}
            {members?.map((m) => (
              <tr key={m.id} className="border-t border-slate-100">
                <td className="px-4 py-3">
                  <p className="font-medium">{m.name}</p>
                  <p className="text-xs text-slate-500">{m.email}</p>
                </td>
                <td className="px-4 py-3">{ROLE_LABEL[m.role]}</td>
                <td className="hidden px-4 py-3 text-slate-600 sm:table-cell">{m.region ?? "–"}</td>
                <td className="px-4 py-3">
                  <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${m.disabled ? "bg-slate-100 text-slate-500" : "bg-brand-50 text-brand-800"}`}>
                    {m.disabled ? "Nonaktif" : "Aktif"}
                  </span>
                </td>
                {canManage && (
                  <td className="px-4 py-3 text-right">
                    {m.role !== "owner" && (
                      <button onClick={() => toggle(m)} disabled={busy === m.id} className={BUTTON_GHOST}>
                        {busy === m.id ? <Busy>Menyimpan…</Busy> : m.disabled ? "Aktifkan" : "Nonaktifkan"}
                      </button>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
