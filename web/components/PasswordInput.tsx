"use client";

import { useState, type InputHTMLAttributes } from "react";

/* Kolom password dengan tombol ikon mata untuk menampilkan atau menyembunyikan isinya. */

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & {
  /** Kelas kolom (border, latar, padding); ruang untuk ikon di kanan ditambahkan otomatis. */
  className?: string;
};

export default function PasswordInput({ className = "", ...props }: Props) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <input {...props} type={visible ? "text" : "password"} className={`${className} w-full pr-11`} />
      <button
        type="button"
        onClick={() => setVisible(!visible)}
        aria-label={visible ? "Sembunyikan password" : "Tampilkan password"}
        aria-pressed={visible}
        title={visible ? "Sembunyikan password" : "Tampilkan password"}
        className="absolute inset-y-0 right-1 my-auto grid h-8 w-9 place-items-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-200"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
          strokeLinejoin="round" className="h-[18px] w-[18px]" aria-hidden>
          {visible ? (
            <>
              <path d="M3 3l18 18" />
              <path d="M10.6 5.1A9.7 9.7 0 0 1 12 5c5 0 8.5 4.2 9.5 7a11.6 11.6 0 0 1-3 4.2M6.6 6.6A11.4 11.4 0 0 0 2.5 12c1 2.8 4.5 7 9.5 7a9.4 9.4 0 0 0 4.4-1.1" />
              <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
            </>
          ) : (
            <>
              <path d="M2.5 12C3.5 9.2 7 5 12 5s8.5 4.2 9.5 7c-1 2.8-4.5 7-9.5 7s-8.5-4.2-9.5-7z" />
              <path d="M12 9a3 3 0 1 1 0 6a3 3 0 1 1 0-6z" />
            </>
          )}
        </svg>
      </button>
    </div>
  );
}
