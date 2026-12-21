"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { api, formatNumber, type PriceTier, type Rules, type Settings, type Term } from "@/lib/api";
import { NumberField } from "./Controls";
import { FieldError, INVALID, useFieldErrors } from "./FormErrors";
import ImportPanel from "./ImportPanel";
import { Busy } from "./Loading";
import { useReloadMe } from "./Session";
import { Alert, BUTTON, BUTTON_GHOST, Field, INPUT } from "./ui";

/* Form di halaman Pengaturan. Setiap form menyimpan bagiannya sendiri lalu mengirim data terbaru ke `onSaved`. */

type FormProps = { settings: Settings; onSaved: (settings: Settings) => void };

function Section({ id, title, note, children }: { id?: string; title: string; note: ReactNode; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-6 rounded-2xl border border-slate-200 bg-white p-5">
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 max-w-3xl text-sm text-slate-500">{note}</p>
      <div className="mt-4">{children}</div>
    </section>
  );
}

/** Status kirim satu form: sibuk, pesan gagal, pesan berhasil. */
function useSave(onSaved: (settings: Settings) => void) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function save(path: string, method: string, body: unknown, message: string | ((s: Settings) => string), key = "save") {
    setBusy(key);
    setError("");
    setSuccess("");
    try {
      const data = await api<Settings>(path, method, body);
      onSaved(data);
      setSuccess(typeof message === "string" ? message : message(data));
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy("");
    }
  }
  const reset = () => { setError(""); setSuccess(""); };
  const status = (error || success) && <Alert tone={error ? "error" : "success"}>{error || success}</Alert>;
  return { busy, save, reset, status };
}

const recheckNote = (s: Settings) =>
  s.quotes_rechecked ? ` Status ${s.quotes_rechecked} penawaran yang belum diputuskan ikut berubah.` : "";

// ---------------------------------------------------------------- nama perusahaan

export function CompanyForm({ settings, onSaved }: FormProps) {
  const reloadMe = useReloadMe();
  const { errors, validate, clear } = useFieldErrors();
  const { busy, save, reset, status } = useSave((s) => { onSaved(s); reloadMe(); });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!validate(e.currentTarget)) return;
    save("/api/settings/company", "PUT", { name: new FormData(e.currentTarget).get("name") }, "Nama perusahaan disimpan.");
  }

  return (
    <Section title="Nama perusahaan" note="Tampil di menu, PDF penawaran, dan halaman yang dibuka pelanggan.">
      <form noValidate onSubmit={submit} className="space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-72 flex-1">
            <Field label="Nama perusahaan" name="name" defaultValue={settings.company.name} required minLength={2} maxLength={80}
              error={errors.name} onChange={() => { clear("name"); reset(); }} />
          </div>
          <button className={`${BUTTON} mt-[1.625rem]`} disabled={!!busy}>{busy ? <Busy>Menyimpan…</Busy> : "Simpan nama"}</button>
        </div>
        {status}
      </form>
    </Section>
  );
}

// ---------------------------------------------------------------- template bidang

export function TemplateForm({ settings, onSaved }: FormProps) {
  const applied = settings.company.template_applied ? settings.company.industry : null;
  const [choice, setChoice] = useState(applied ?? "");
  const [confirming, setConfirming] = useState(false);
  const [missing, setMissing] = useState("");
  const { busy, save, reset, status } = useSave(onSaved);
  const picked = settings.templates.find((t) => t.key === choice);

  async function apply() {
    if (!picked) return setMissing("Pilih salah satu bidang usaha.");
    if (applied && !confirming) return setConfirming(true);
    await save("/api/settings/template", "POST", { template: picked.key },
      (s) => `Template ${picked.name} diterapkan.${recheckNote(s)}`);
    setConfirming(false);
  }

  return (
    <Section title="Bidang usaha" note="Template mengisi aturan diskon, tingkat harga, dan kamus istilah sebagai titik awal. Semuanya bisa Anda ubah di bawah.">
      <div role="radiogroup" aria-label="Bidang usaha" className="grid gap-3 md:grid-cols-3">
        {settings.templates.map((t) => (
          <button key={t.key} type="button" role="radio" aria-checked={choice === t.key}
            onClick={() => { setChoice(t.key); setConfirming(false); setMissing(""); reset(); }}
            className={`flex flex-col rounded-xl border p-4 text-left outline-none transition focus-visible:ring-2 focus-visible:ring-brand-100 ${choice === t.key ? "border-brand-600 bg-brand-50/60" : "border-slate-200 hover:border-slate-300"}`}>
            <span className="flex items-start justify-between gap-2">
              <span className="text-sm font-semibold">{t.name}</span>
              {applied === t.key && <span className="shrink-0 rounded-full bg-brand-100 px-2 py-0.5 text-[11px] font-medium text-brand-800">Dipakai</span>}
            </span>
            <span className="mt-1 text-xs text-slate-500">{t.description}</span>
            <span className="mt-auto space-y-0.5 pt-3 text-xs text-slate-600">
              <span className="block">Diskon sales {t.rules.sales_discount_max}%, manajer {t.rules.manager_discount_max}%</span>
              <span className="block">{t.tiers.map((x) => `${x.name} ${x.min_qty}+`).join(" · ")}</span>
              <span className="block">{t.glossary_count ? `${t.glossary_count} istilah kamus` : "Kamus kosong"}</span>
            </span>
          </button>
        ))}
      </div>
      <FieldError message={missing} className="mt-2" />
      {confirming && (
        <p className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
          Aturan diskon dan tingkat harga saat ini akan diganti dengan isi template {picked?.name}. Istilah di kamus Anda tetap ada.
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" onClick={apply} disabled={!!busy} className={BUTTON}>
          {busy ? <Busy>Menerapkan…</Busy> : confirming ? "Ya, ganti aturan" : "Terapkan template"}
        </button>
        {confirming && <button type="button" onClick={() => setConfirming(false)} className={BUTTON_GHOST}>Batal</button>}
      </div>
      {status && <div className="mt-4">{status}</div>}
    </Section>
  );
}

// ---------------------------------------------------------------- aturan diskon

const RULE_FIELDS: { name: keyof Rules; label: string; note: string; suffix: string; min: number; max: number; step: number }[] = [
  { name: "sales_discount_max", label: "Batas diskon sales", note: "Sampai batas ini sales tidak perlu persetujuan.", suffix: "%", min: 0, max: 90, step: 0.01 },
  { name: "manager_discount_max", label: "Batas diskon manajer", note: "Di atas batas ini penawaran ditolak sistem.", suffix: "%", min: 0, max: 90, step: 0.01 },
  { name: "min_margin_pct", label: "Margin minimum", note: "Harga terendah = harga pokok ditambah persentase ini.", suffix: "%", min: 0, max: 90, step: 0.01 },
  { name: "quote_valid_days", label: "Masa berlaku penawaran", note: "Dihitung sejak penawaran disetujui.", suffix: "hari", min: 1, max: 90, step: 1 },
];

export function RulesForm({ settings, onSaved }: FormProps) {
  const [values, setValues] = useState(() => toText(settings.rules));
  const { errors, validate, clear } = useFieldErrors();
  const { busy, save, reset, status } = useSave(onSaved);

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const crossed = Number(values.sales_discount_max) > Number(values.manager_discount_max);
    if (!validate(e.currentTarget, { sales_discount_max: crossed && "Tidak boleh lebih besar dari batas manajer." })) return;
    const body = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Number(v)]));
    save("/api/settings/rules", "PUT", body, (s) => `Aturan disimpan.${recheckNote(s)}`);
  }

  return (
    <Section id="aturan" title="Aturan diskon dan margin"
      note="Berlaku langsung untuk form penawaran, asisten AI, dan persetujuan. Draf dan antrian persetujuan dicek ulang dengan aturan baru; penawaran yang sudah disetujui tidak berubah.">
      <form noValidate onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {RULE_FIELDS.map((f) => (
            <label key={f.name} className="block space-y-1.5">
              <span className="text-sm font-medium">{f.label}</span>
              <NumberField name={f.name} data-label={f.label} required min={f.min} max={f.max} step={f.step} suffix={f.suffix}
                value={values[f.name]} invalid={!!errors[f.name]}
                onValue={(v) => { setValues({ ...values, [f.name]: v }); clear(f.name); reset(); }} />
              <FieldError message={errors[f.name]} />
              <span className="block text-xs text-slate-500">{f.note}</span>
            </label>
          ))}
        </div>
        <button className={BUTTON} disabled={!!busy}>{busy ? <Busy>Menyimpan…</Busy> : "Simpan aturan"}</button>
        {status}
      </form>
    </Section>
  );
}

function toText(rules: Rules): Record<keyof Rules, string> {
  return Object.fromEntries(Object.entries(rules).map(([k, v]) => [k, String(v)])) as Record<keyof Rules, string>;
}

// ---------------------------------------------------------------- tingkat harga

const MAX_TIERS = 6;
type TierRow = { key: number; name: string; min_qty: string; discount_pct: string };
const toRows = (tiers: PriceTier[]): TierRow[] =>
  tiers.map((t, i) => ({ key: i, name: t.name, min_qty: String(t.min_qty), discount_pct: String(t.discount_pct) }));

export function TiersForm({ settings, onSaved }: FormProps) {
  const [rows, setRows] = useState(() => toRows(settings.tiers));
  const [nextKey, setNextKey] = useState(100);
  const { errors, validate, clear, reset: resetErrors } = useFieldErrors();
  const { busy, save, reset, status } = useSave(onSaved);

  const change = (key: number, field: "name" | "min_qty" | "discount_pct", value: string) => {
    setRows(rows.map((r) => (r.key === key ? { ...r, [field]: value } : r)));
    clear(`${field}-${key}`);
    reset();
  };

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const extra: Record<string, string | false> = {};
    const sorted = [...rows].sort((a, b) => Number(a.min_qty) - Number(b.min_qty));
    if (Number(sorted[0].min_qty) !== 1) extra[`min_qty-${sorted[0].key}`] = "Tingkat pertama harus mulai dari 1.";
    sorted.forEach((r, i) => {
      const before = sorted[i - 1];
      if (before && Number(before.min_qty) === Number(r.min_qty)) extra[`min_qty-${r.key}`] = "Jumlah ini sudah dipakai tingkat lain.";
      else if (before && Number(r.discount_pct) < Number(before.discount_pct)) extra[`discount_pct-${r.key}`] = `Tidak boleh lebih kecil dari ${before.name || "tingkat sebelumnya"}.`;
      if (rows.some((o) => o.key < r.key && o.name.trim() && o.name.trim().toLowerCase() === r.name.trim().toLowerCase())) extra[`name-${r.key}`] = "Nama tingkat sudah dipakai.";
    });
    if (!validate(e.currentTarget, extra)) return;
    const tiers = sorted.map((r) => ({ name: r.name, min_qty: Number(r.min_qty), discount_pct: Number(r.discount_pct) }));
    save("/api/settings/tiers", "PUT", { tiers }, "Tingkat harga disimpan. Draf lama memakai harga baru setelah diubah.").then((ok) => ok && setRows(sorted));
  }

  return (
    <Section title="Tingkat harga" note="Potongan otomatis dari harga dasar menurut jumlah per baris. Diskon tambahan dari sales dihitung setelah potongan ini.">
      <form noValidate onSubmit={submit} className="space-y-4">
        <div className="max-w-3xl space-y-3">
          <div className="hidden grid-cols-[1fr_9rem_9rem_2.5rem] gap-3 text-xs font-medium text-slate-500 sm:grid" aria-hidden>
            <span>Nama tingkat</span><span>Mulai jumlah</span><span>Potongan</span>
          </div>
          {rows.map((r) => (
            <div key={r.key} className="grid grid-cols-[1fr_1fr_2.5rem] items-start gap-3 sm:grid-cols-[1fr_9rem_9rem_2.5rem]">
              <div className="col-span-3 space-y-1 sm:col-span-1">
                <input name={`name-${r.key}`} data-label="Nama tingkat" aria-label="Nama tingkat" required maxLength={30} value={r.name}
                  onChange={(e) => change(r.key, "name", e.target.value)} className={`${INPUT} ${errors[`name-${r.key}`] ? INVALID : ""}`} />
                <FieldError message={errors[`name-${r.key}`]} />
              </div>
              <div className="space-y-1">
                <NumberField name={`min_qty-${r.key}`} data-label="Jumlah" aria-label={`Mulai jumlah ${r.name}`} required min={1} max={1000000}
                  value={r.min_qty} invalid={!!errors[`min_qty-${r.key}`]} onValue={(v) => change(r.key, "min_qty", v)} />
                <FieldError message={errors[`min_qty-${r.key}`]} />
              </div>
              <div className="space-y-1">
                <NumberField name={`discount_pct-${r.key}`} data-label="Potongan" aria-label={`Potongan ${r.name}`} required min={0} max={90} step={0.01} suffix="%"
                  value={r.discount_pct} invalid={!!errors[`discount_pct-${r.key}`]} onValue={(v) => change(r.key, "discount_pct", v)} />
                <FieldError message={errors[`discount_pct-${r.key}`]} />
              </div>
              <DeleteButton label={`Hapus tingkat ${r.name}`} disabled={rows.length === 1}
                onClick={() => { setRows(rows.filter((x) => x.key !== r.key)); resetErrors(); reset(); }} />
            </div>
          ))}
        </div>
        {settings.below_margin.length > 0 && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
            <p className="font-medium">Ada produk yang selalu ditolak di tingkat ini karena harganya di bawah margin minimum:</p>
            <ul className="mt-1 space-y-0.5">
              {settings.below_margin.map((w) => (
                <li key={w.tier}>{w.tier}: {formatNumber(w.count)} produk ({w.examples.join(", ")}{w.count > w.examples.length ? ", …" : ""})</li>
              ))}
            </ul>
          </div>
        )}
        <div className="flex flex-wrap gap-3">
          <button className={BUTTON} disabled={!!busy}>{busy ? <Busy>Menyimpan…</Busy> : "Simpan tingkat harga"}</button>
          <button type="button" disabled={rows.length >= MAX_TIERS} className={BUTTON_GHOST}
            onClick={() => { setRows([...rows, { key: nextKey, name: "", min_qty: "", discount_pct: "" }]); setNextKey(nextKey + 1); reset(); }}>
            Tambah tingkat
          </button>
        </div>
        {status}
      </form>
    </Section>
  );
}

function DeleteButton({ label, onClick, disabled }: { label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" aria-label={label} onClick={onClick} disabled={disabled}
      className="grid h-10 w-10 place-items-center rounded-lg text-slate-400 transition hover:bg-red-50 hover:text-red-600 disabled:pointer-events-none disabled:opacity-30">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} className="h-4 w-4" aria-hidden>
        <path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.5h9.4L17.5 7" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
  );
}

// ---------------------------------------------------------------- kamus istilah

const GLOSSARY_TEMPLATE = `istilah;arti
krt;karton
semen 50;Semen Portland 50 kg
beras 25;Beras Premium 25 kg atau Beras Medium 25 kg (tanyakan)
`;
const GLOSSARY_COLUMNS = [
  { name: "istilah", note: "singkatan atau sebutan, maksimal 40 karakter", required: true },
  { name: "arti", note: "nama satuan atau produk, maksimal 120 karakter", required: true },
];

export function GlossaryForm({ settings, onSaved, onImported }: FormProps & { onImported: () => void }) {
  const [editing, setEditing] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const { errors, validate, clear } = useFieldErrors();
  const { busy, save, reset, status } = useSave(onSaved);
  const q = query.trim().toLowerCase();
  const shown = settings.glossary.filter((g) => !q || g.term.includes(q) || g.meaning.toLowerCase().includes(q));

  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    if (!validate(form)) return;
    const data = new FormData(form);
    const ok = await save("/api/settings/glossary", "POST", { term: data.get("term"), meaning: data.get("meaning") }, "Istilah ditambahkan.");
    if (ok) {
      form.reset();
      form.querySelector("input")?.focus();
    }
  }

  return (
    <>
      <Section title="Kamus istilah"
        note={<>Dipakai asisten untuk memahami singkatan sales. Jika satu istilah bisa berarti beberapa produk, tulis semuanya dan tambahkan “(tanyakan)”. {settings.glossary.length} dari {settings.glossary_max} istilah.</>}>
        <form noValidate onSubmit={add} className="grid items-start gap-3 sm:grid-cols-[14rem_1fr_auto]">
          <Field label="Istilah" name="term" required maxLength={40} placeholder="mis. semen 50" error={errors.term} onChange={() => { clear("term"); reset(); }} />
          <Field label="Arti" name="meaning" required maxLength={120} placeholder="mis. Semen Portland 50 kg" error={errors.meaning} onChange={() => { clear("meaning"); reset(); }} />
          <button className={`${BUTTON} sm:mt-[1.625rem]`} disabled={!!busy}>{busy === "save" ? <Busy>Menambah…</Busy> : "Tambah"}</button>
        </form>
        {status && <div className="mt-3">{status}</div>}
        {settings.glossary.length > 8 && (
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cari istilah" aria-label="Cari istilah" className={`${INPUT} mt-4 max-w-xs`} />
        )}
        <ul className="mt-4 max-h-96 divide-y divide-slate-100 overflow-y-auto border-t border-slate-100">
          {shown.length === 0 && <li className="py-6 text-center text-sm text-slate-500">{q ? "Tidak ada istilah yang cocok." : "Kamus masih kosong."}</li>}
          {shown.map((g) => editing === g.id ? (
            <TermEditor key={g.id} entry={g} busy={busy === `edit-${g.id}`} onCancel={() => setEditing(null)}
              onSave={async (term, meaning) => {
                if (await save(`/api/settings/glossary/${g.id}`, "PUT", { term, meaning }, "Istilah disimpan.", `edit-${g.id}`)) setEditing(null);
              }} />
          ) : (
            <li key={g.id} className="flex items-center gap-3 py-1.5 text-sm">
              <span className="w-40 shrink-0 break-words font-medium">{g.term}</span>
              <span className="min-w-0 flex-1 break-words text-slate-600">{g.meaning}</span>
              <button type="button" onClick={() => { setEditing(g.id); reset(); }} aria-label={`Ubah ${g.term}`} className="rounded-lg px-2.5 py-1.5 text-sm font-medium text-brand-700 hover:bg-brand-50">Ubah</button>
              <DeleteButton label={`Hapus ${g.term}`} disabled={!!busy}
                onClick={() => save(`/api/settings/glossary/${g.id}`, "DELETE", undefined, `Istilah “${g.term}” dihapus.`, `delete-${g.id}`)} />
            </li>
          ))}
        </ul>
      </Section>
      <ImportPanel title="Import kamus dari CSV" endpoint="/api/settings/glossary/import" template={GLOSSARY_TEMPLATE}
        templateName="contoh-kamus.csv" columns={GLOSSARY_COLUMNS} onDone={onImported} />
    </>
  );
}

function TermEditor({ entry, busy, onSave, onCancel }: { entry: Term; busy: boolean; onSave: (term: string, meaning: string) => void; onCancel: () => void }) {
  const { errors, validate, clear } = useFieldErrors();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!validate(e.currentTarget)) return;
    const data = new FormData(e.currentTarget);
    onSave(String(data.get("term")), String(data.get("meaning")));
  }
  return (
    <li className="py-2">
      <form noValidate onSubmit={submit} className="grid items-start gap-2 sm:grid-cols-[14rem_1fr_auto_auto]">
        <div className="space-y-1">
          <input name="term" aria-label="Istilah" defaultValue={entry.term} required maxLength={40} autoFocus onChange={() => clear("term")} className={`${INPUT} ${errors.term ? INVALID : ""}`} />
          <FieldError message={errors.term} />
        </div>
        <div className="space-y-1">
          <input name="meaning" aria-label="Arti" defaultValue={entry.meaning} required maxLength={120} onChange={() => clear("meaning")} className={`${INPUT} ${errors.meaning ? INVALID : ""}`} />
          <FieldError message={errors.meaning} />
        </div>
        <button className={BUTTON} disabled={busy}>{busy ? <Busy>Menyimpan…</Busy> : "Simpan"}</button>
        <button type="button" onClick={onCancel} className={`${BUTTON_GHOST} py-2.5`}>Batal</button>
      </form>
    </li>
  );
}
