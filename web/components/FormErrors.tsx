"use client";

import { useCallback, useState } from "react";

/*
 * Validasi form yang dijalankan saat tombol kirim diklik, bukan saat mengetik.
 *
 * Pakai bersama <form noValidate>: aturan tetap ditulis sebagai atribut biasa (required,
 * minLength, min, max, type="email"), tetapi pesannya ditampilkan di bawah kolom dengan
 * bahasa kita sendiri, bukan gelembung bawaan browser. Setiap kolom wajib punya `name`;
 * nama kolom di pesan diambil dari data-label, aria-label, lalu placeholder.
 *
 *   const { errors, validate, clear } = useFieldErrors();
 *   function submit(e) { e.preventDefault(); if (!validate(e.currentTarget)) return; ... }
 *   <input name="email" required onChange={(e) => { setEmail(e.target.value); clear("email"); }} />
 *   <FieldError message={errors.email} />
 */

type Field = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
export type Errors = Record<string, string>;
/** Aturan tambahan di luar atribut HTML, mis. { confirm: beda && "Konfirmasi password tidak sama." } */
export type Extra = Record<string, string | false | null | undefined>;

/** Kelas untuk kolom yang sedang bermasalah. */
export const INVALID = "border-red-400! bg-red-50/60!";

function labelOf(el: Field): string {
  return el.dataset.label || el.getAttribute("aria-label") || ("placeholder" in el && el.placeholder) || "Kolom ini";
}

/** Pesan untuk satu kolom, atau "" jika kolom sudah benar. */
export function messageFor(el: Field): string {
  const label = labelOf(el);
  if (el instanceof HTMLInputElement && el.type === "checkbox") {
    return el.required && !el.checked ? el.dataset.message || "Centang pernyataan ini dulu." : "";
  }
  if (el.validity.badInput) return `${label} harus berupa angka.`;
  const value = el.value.trim();
  if (!value) return el.required ? `${label} wajib diisi.` : "";
  // Dihitung sendiri: validity.tooShort hanya aktif setelah pengguna mengetik langsung di kolom.
  if (!(el instanceof HTMLSelectElement) && el.minLength > 0 && value.length < el.minLength) {
    return `${label} minimal ${el.minLength} karakter.`;
  }
  if (el.validity.typeMismatch && el.type === "email") return "Format email belum benar, contoh: nama@domain.com.";
  if (el.validity.rangeUnderflow) return `${label} minimal ${(el as HTMLInputElement).min}.`;
  if (el.validity.rangeOverflow) return `${label} maksimal ${(el as HTMLInputElement).max}.`;
  if (el.validity.stepMismatch) return Number((el as HTMLInputElement).step) < 1 ? `${label} maksimal dua angka desimal.` : `${label} harus bilangan bulat.`;
  if (el.validity.patternMismatch) return el.title || `${label} formatnya belum sesuai.`;
  return "";
}

export function useFieldErrors() {
  const [errors, setErrors] = useState<Errors>({});

  /** Periksa semua kolom form (ditambah aturan `extra`), tampilkan pesannya, fokus ke kolom
   *  pertama yang salah. Hasil true berarti form boleh dikirim. */
  const validate = useCallback((form: EventTarget | null, extra: Extra = {}) => {
    const next: Errors = {};
    const fields = form instanceof HTMLFormElement ? (Array.from(form.elements) as Field[]).filter((el) => el.name && "validity" in el) : [];
    for (const el of fields) {
      const message = el.disabled ? "" : messageFor(el);
      if (message && !next[el.name]) next[el.name] = message;
    }
    for (const [name, message] of Object.entries(extra)) {
      if (message && !next[name]) next[name] = message;
    }
    setErrors(next);
    fields.find((el) => next[el.name])?.focus();
    return Object.keys(next).length === 0;
  }, []);

  /** Hapus pesan satu kolom saat isinya diubah. Pesan baru hanya muncul di klik berikutnya. */
  const clear = useCallback((name: string) => {
    setErrors((old) => {
      if (!(name in old)) return old;
      const next = { ...old };
      delete next[name];
      return next;
    });
  }, []);

  /** Tampilkan satu pesan tanpa form, untuk tombol biasa (mis. check-in tanpa centang). */
  const show = useCallback((name: string, message: string) => setErrors({ [name]: message }), []);
  const reset = useCallback(() => setErrors({}), []);

  return { errors, validate, clear, show, reset };
}

export function FieldError({ message, className = "" }: { message?: string; className?: string }) {
  if (!message) return null;
  return (
    <p role="alert" className={`flex items-center gap-1 text-xs font-medium text-red-600 ${className}`}>
      <svg viewBox="0 0 20 20" fill="currentColor" className="h-3.5 w-3.5 shrink-0" aria-hidden>
        <path fillRule="evenodd" d="M10 18a8 8 0 1 0 0-16 8 8 0 0 0 0 16Zm.75-11.5a.75.75 0 0 0-1.5 0v4a.75.75 0 0 0 1.5 0v-4ZM10 14.5a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z" clipRule="evenodd" />
      </svg>
      {message}
    </p>
  );
}
