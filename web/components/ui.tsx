"use client";

import Link from "next/link";
import type { InputHTMLAttributes, ReactNode } from "react";
import { FieldError, INVALID } from "./FormErrors";
import PasswordInput from "./PasswordInput";

export const INPUT =
  "w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm outline-none transition focus:border-brand-600 focus:ring-2 focus:ring-brand-100";
export const BUTTON =
  "inline-flex items-center justify-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-60";
export const BUTTON_GHOST =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-ink transition hover:bg-slate-50 disabled:opacity-60";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-semibold tracking-tight text-ink ${className}`}>
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-700 text-white">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-4.5 w-4.5" aria-hidden>
          <path d="M3 7l9-4 9 4-9 4-9-4z" strokeLinejoin="round" />
          <path d="M3 7v10l9 4 9-4V7M12 11v10" strokeLinejoin="round" />
        </svg>
      </span>
      Tom Niaga
    </span>
  );
}

/** Kartu tengah untuk halaman masuk, daftar, dan undangan. */
export function AuthCard({ title, subtitle, children, footer }: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <main className="grid min-h-screen place-items-center px-4 py-10">
      <div className="w-full max-w-md">
        <Link href="/" className="mb-6 flex justify-center"><Logo /></Link>
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          <h1 className="text-xl font-semibold text-ink">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
          <div className="mt-6">{children}</div>
        </div>
        {footer && <p className="mt-5 text-center text-sm text-slate-500">{footer}</p>}
      </div>
    </main>
  );
}

type FieldProps = InputHTMLAttributes<HTMLInputElement> & { label: string; name: string; error?: string };

/** Kolom dengan label dan pesan error yang muncul setelah tombol kirim diklik. */
export function Field({ label, name, error, type = "text", ...props }: FieldProps) {
  const className = `${INPUT} ${error ? INVALID : ""}`;
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium text-ink">{label}</span>
      {type === "password" ? (
        <PasswordInput name={name} data-label={label} className={className} {...props} />
      ) : (
        <input name={name} type={type} data-label={label} className={className} {...props} />
      )}
      <FieldError message={error} />
    </label>
  );
}

export function Alert({ children, tone = "error" }: { children: ReactNode; tone?: "error" | "success" }) {
  const style = tone === "error" ? "border-red-200 bg-red-50 text-red-700" : "border-brand-100 bg-brand-50 text-brand-800";
  return <div role="alert" className={`rounded-xl border px-3.5 py-2.5 text-sm ${style}`}>{children}</div>;
}
