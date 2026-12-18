"use client";

import { useRef, useState } from "react";
import { api, ApiError, type RowError } from "@/lib/api";
import { FieldError } from "./FormErrors";
import { Alert, BUTTON, BUTTON_GHOST } from "./ui";

type Props = {
  title: string;
  endpoint: string;
  /** Isi file contoh: baris judul kolom dan beberapa baris contoh. */
  template: string;
  templateName: string;
  columns: { name: string; note: string; required?: boolean }[];
  onDone: () => void;
};

/** Panel import CSV: pilih file, kirim, tampilkan hasil atau daftar baris yang salah. */
export default function ImportPanel({ title, endpoint, template, templateName, columns, onDone }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [fileError, setFileError] = useState("");
  const [error, setError] = useState("");
  const [rows, setRows] = useState<RowError[]>([]);
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);

  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob(["﻿" + template], { type: "text/csv;charset=utf-8" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: templateName });
    link.click();
    URL.revokeObjectURL(url);
  }

  async function upload() {
    setError("");
    setRows([]);
    setResult("");
    const file = input.current?.files?.[0];
    if (!file) return setFileError("Pilih file CSV dulu.");
    if (!/\.csv$/i.test(file.name)) return setFileError("File harus berformat .csv (simpan dari Excel sebagai CSV).");
    if (file.size > 2_000_000) return setFileError("File terlalu besar (maksimal 2 MB).");
    setBusy(true);
    try {
      const data = await api<{ created: number; updated: number }>(endpoint, "POST", { csv: await file.text() });
      setResult(`${data.created} data baru ditambahkan, ${data.updated} data diperbarui.`);
      if (input.current) input.current.value = "";
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setRows(e instanceof ApiError ? e.errors : []);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-slate-500">
            Data dengan kunci yang sama diperbarui, sisanya ditambahkan. Jika ada baris yang salah, tidak ada yang disimpan.
          </p>
        </div>
        <button type="button" onClick={downloadTemplate} className={BUTTON_GHOST}>Unduh contoh CSV</button>
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-1 text-xs text-slate-500 sm:grid-cols-2">
        {columns.map((c) => (
          <div key={c.name}>
            <dt className="inline font-mono font-medium text-ink">{c.name}</dt>
            {c.required && <span className="text-red-600">*</span>} <dd className="inline">{c.note}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <input ref={input} type="file" accept=".csv,text/csv" aria-label="File CSV" onChange={() => setFileError("")}
          className="text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-sm file:font-medium" />
        <button type="button" onClick={upload} disabled={busy} className={BUTTON}>{busy ? "Mengimpor…" : "Import"}</button>
      </div>
      <FieldError message={fileError} className="mt-2" />
      {result && <div className="mt-4"><Alert tone="success">{result}</Alert></div>}
      {error && (
        <div className="mt-4 space-y-2">
          <Alert>{error}</Alert>
          {rows.length > 0 && (
            <ul className="max-h-56 overflow-auto rounded-xl border border-red-100 text-sm">
              {rows.map((r, i) => (
                <li key={i} className="flex gap-3 border-b border-red-50 px-3 py-1.5 last:border-0">
                  <span className="w-16 shrink-0 font-medium text-red-700">Baris {r.row}</span>
                  <span className="text-slate-700">{r.message}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
