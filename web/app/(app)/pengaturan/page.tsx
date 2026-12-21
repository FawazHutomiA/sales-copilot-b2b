"use client";

import { useCallback, useEffect, useState } from "react";
import { Skeleton } from "@/components/Loading";
import { useMe } from "@/components/Session";
import { CompanyForm, GlossaryForm, RulesForm, TemplateForm, TiersForm } from "@/components/SettingsForms";
import { Alert } from "@/components/ui";
import { api, type Settings } from "@/lib/api";

/** Pengaturan perusahaan, khusus owner. */
export default function SettingsPage() {
  const me = useMe();
  const allowed = me.permissions.includes("manage_settings");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState("");
  const [templateRun, setTemplateRun] = useState(0);

  const load = useCallback(() => {
    if (!allowed) return;
    api<Settings>("/api/settings").then(setSettings).catch((e) => setError((e as Error).message));
  }, [allowed]);
  useEffect(load, [load]);

  // Tautan dari beranda (#aturan) baru punya tujuan setelah data dimuat.
  const ready = settings !== null;
  useEffect(() => {
    if (ready && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [ready]);

  if (!allowed) return <Alert>Pengaturan hanya untuk owner.</Alert>;
  // Template mengganti aturan dan tingkat harga, jadi isi kedua form dibuat ulang setelahnya.
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Pengaturan</h1>
        <p className="mt-1 text-sm text-slate-500">Aturan harga, kamus, dan identitas {me.tenant.name}.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      {!settings && !error && (
        <div className="space-y-6" role="status" aria-label="Memuat pengaturan">
          {["h-64", "h-48", "h-64"].map((h, i) => <Skeleton key={i} className={`${h} rounded-2xl`} />)}
        </div>
      )}
      {settings && (
        <>
          <TemplateForm settings={settings} onSaved={(s) => { setSettings(s); setTemplateRun((n) => n + 1); }} />
          <RulesForm key={`rules-${templateRun}`} settings={settings} onSaved={setSettings} />
          <TiersForm key={`tiers-${templateRun}`} settings={settings} onSaved={setSettings} />
          <GlossaryForm settings={settings} onSaved={setSettings} onImported={load} />
          <CompanyForm settings={settings} onSaved={setSettings} />
        </>
      )}
    </div>
  );
}
