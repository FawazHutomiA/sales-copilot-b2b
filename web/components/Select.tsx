"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

/*
 * Dropdown pengganti <select> bawaan browser.
 *
 * - Daftar pilihan dirender di document.body (portal) sehingga tidak terpotong tabel yang bisa
 *   digeser, dan otomatis membuka ke atas jika ruang di bawah sempit.
 * - Kolom cari muncul otomatis jika pilihan lebih dari 7.
 * - Keyboard: panah, Home/End, Enter, Esc, Tab; mengetik langsung masuk ke kolom cari.
 * - Bekerja dengan useFieldErrors: input tersembunyi membawa `name`, `required`, dan `data-label`,
 *   jadi pesan "wajib diisi" muncul saat tombol kirim diklik seperti kolom lain.
 */

export type Option = { value: string; label: string; hint?: string };

type Props = {
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  /** Nama untuk pembaca layar dan pesan validasi. */
  label: string;
  placeholder?: string;
  name?: string;
  required?: boolean;
  invalid?: boolean;
  searchable?: boolean;
  className?: string;
  /** Kelas tambahan untuk tombol (mis. ukuran lebih kecil). */
  buttonClassName?: string;
  /** Tampilkan keterangan pilihan juga di tombol (default ya). */
  hintInButton?: boolean;
};

const MARGIN = 6;

function normalize(text: string) {
  return text.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}

export default function Select({
  value, onChange, options, label, placeholder = "Pilih", name, required, invalid, searchable,
  className = "", buttonClassName = "", hintInButton = true,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [place, setPlace] = useState<{ left: number; top: number; width: number; up: boolean; max: number } | null>(null);
  const listId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const popover = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const withSearch = searchable ?? options.length > 7;
  const selected = options.find((o) => o.value === value);

  const shown = useMemo(() => {
    const q = normalize(query.trim());
    return q ? options.filter((o) => normalize(`${o.label} ${o.hint ?? ""}`).includes(q)) : options;
  }, [options, query]);

  const close = useCallback((focus = true) => {
    setOpen(false);
    setPlace(null);
    setQuery("");
    if (focus) button.current?.focus();
  }, []);

  function show() {
    setActive(Math.max(0, options.findIndex((o) => o.value === value)));
    setOpen(true);
  }

  function pick(option: Option | undefined) {
    if (!option) return;
    onChange(option.value);
    close();
  }

  // Posisi daftar mengikuti tombol, termasuk saat halaman atau tabel digeser.
  useLayoutEffect(() => {
    if (!open) return;
    const update = () => {
      const r = button.current?.getBoundingClientRect();
      if (!r) return;
      const below = window.innerHeight - r.bottom - MARGIN * 2;
      const above = r.top - MARGIN * 2;
      const up = below < 240 && above > below;
      const width = Math.min(Math.max(r.width, 280), window.innerWidth - MARGIN * 2);
      const left = Math.min(Math.max(MARGIN, r.left), window.innerWidth - width - MARGIN);
      setPlace({ left, width, up, top: up ? r.top - MARGIN : r.bottom + MARGIN, max: Math.min(320, up ? above : below) });
    };
    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
    };
  }, [open]);

  // Klik di luar menutup daftar.
  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!popover.current?.contains(target) && !button.current?.contains(target)) close(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open, close]);

  const mounted = place !== null;
  useEffect(() => {
    if (open && mounted && withSearch) search.current?.focus();
  }, [open, mounted, withSearch]);

  useEffect(() => {
    list.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active, open]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) {
        e.preventDefault();
        show();
      } else if (withSearch && e.key.length === 1 && !e.metaKey && !e.ctrlKey) {
        show();
        setQuery(e.key);
        e.preventDefault();
      }
      return;
    }
    const last = shown.length - 1;
    const moves: Record<string, number> = {
      ArrowDown: Math.min(last, active + 1),
      ArrowUp: Math.max(0, active - 1),
      Home: 0,
      End: last,
    };
    if (e.key in moves) {
      e.preventDefault();
      setActive(moves[e.key]);
    } else if (e.key === "Enter" || (e.key === " " && !withSearch)) {
      e.preventDefault();
      pick(shown[active]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Tab") {
      close(false);
    }
  }

  const ring = open
    ? "border-brand-600 ring-2 ring-brand-100"
    : invalid
      ? "border-red-400 bg-red-50/60"
      : "border-slate-200 hover:border-slate-300";

  return (
    <div className={`relative ${className}`}>
      {name && (
        <input
          tabIndex={-1}
          aria-hidden
          readOnly
          name={name}
          required={required}
          data-label={label}
          value={value}
          onFocus={() => button.current?.focus()}
          className="pointer-events-none absolute inset-0 h-full w-full opacity-0"
        />
      )}
      <button
        ref={button}
        type="button"
        role="combobox"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-invalid={invalid || undefined}
        onClick={() => (open ? close() : show())}
        onKeyDown={onKeyDown}
        className={`relative flex w-full items-center justify-between gap-3 rounded-xl border bg-white px-3.5 py-2.5 text-left text-sm outline-none transition focus-visible:border-brand-600 focus-visible:ring-2 focus-visible:ring-brand-100 ${ring} ${buttonClassName}`}
      >
        <span className={`truncate ${selected ? "" : "text-slate-400"}`}>
          {selected ? selected.label : placeholder}
          {hintInButton && selected?.hint && <span className="ml-1.5 text-slate-400">· {selected.hint}</span>}
        </span>
        <svg viewBox="0 0 24 24" aria-hidden fill="none" stroke="currentColor" strokeWidth={2}
          className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${open ? "rotate-180" : ""}`}>
          <path d="M6 9l6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>

      {open && place && createPortal(
        <div
          ref={popover}
          onKeyDown={onKeyDown}
          style={{ left: place.left, width: place.width, top: place.up ? undefined : place.top,
            bottom: place.up ? window.innerHeight - place.top : undefined, maxHeight: place.max }}
          className="animate-pop-in fixed z-50 flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl shadow-slate-900/10"
        >
          {withSearch && (
            <div className="border-b border-slate-100 p-1.5">
              <div className="flex items-center gap-2 rounded-lg bg-slate-50 px-2.5">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-4 w-4 text-slate-400" aria-hidden>
                  <circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" strokeLinecap="round" />
                </svg>
                <input
                  ref={search}
                  value={query}
                  onChange={(e) => { setQuery(e.target.value); setActive(0); }}
                  placeholder="Cari…"
                  aria-label={`Cari ${label.toLowerCase()}`}
                  aria-controls={listId}
                  aria-activedescendant={shown[active] ? `${listId}-${active}` : undefined}
                  className="w-full bg-transparent py-2 text-sm outline-none placeholder:text-slate-400"
                />
              </div>
            </div>
          )}
          <ul ref={list} id={listId} role="listbox" aria-label={label} className="overflow-y-auto p-1">
            {shown.length === 0 && <li className="px-3 py-6 text-center text-sm text-slate-400">Tidak ada yang cocok</li>}
            {shown.map((o, i) => {
              const isSelected = o.value === value;
              return (
                <li
                  key={o.value}
                  id={`${listId}-${i}`}
                  data-index={i}
                  role="option"
                  aria-selected={isSelected}
                  onPointerMove={() => setActive(i)}
                  onClick={() => pick(o)}
                  className={`flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm ${
                    i === active ? "bg-brand-50 text-brand-800" : "text-ink"
                  } ${isSelected ? "font-semibold" : ""}`}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{o.label}</span>
                    {o.hint && <span className="block text-xs font-normal leading-snug text-slate-500">{o.hint}</span>}
                  </span>
                  {isSelected && (
                    <svg viewBox="0 0 24 24" aria-hidden fill="none" stroke="currentColor" strokeWidth={2.2} className="h-4 w-4 shrink-0 text-brand-700">
                      <path d="M5 12l5 5L20 7" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </li>
              );
            })}
          </ul>
        </div>,
        document.body,
      )}
    </div>
  );
}
