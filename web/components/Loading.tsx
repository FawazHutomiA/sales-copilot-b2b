/* Komponen loading: spinner, kerangka (skeleton) tabel/kartu, dan layar muat penuh.
   Semua gerak memakai CSS di globals.css dan berhenti jika pengguna memilih "kurangi gerakan". */

/** Spinner cincin dua warna. Ukuran mengikuti `size` (px). */
export function Spinner({ size = 18, className = "", label }: { size?: number; className?: string; label?: string }) {
  return (
    <span role={label ? "status" : undefined} aria-label={label} className={`inline-flex shrink-0 ${className}`}>
      <svg viewBox="0 0 24 24" width={size} height={size} className="animate-orbit" aria-hidden>
        <circle cx="12" cy="12" r="9.5" fill="none" stroke="currentColor" strokeOpacity="0.18" strokeWidth="3" />
        <path d="M12 2.5a9.5 9.5 0 0 1 9.5 9.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      </svg>
    </span>
  );
}

/** Balok abu-abu berkilau sebagai pengganti teks yang belum dimuat. */
export function Skeleton({ className = "" }: { className?: string }) {
  return <span aria-hidden className={`skeleton block rounded-md ${className}`} />;
}

const WIDTHS = ["w-3/4", "w-1/2", "w-2/3", "w-5/12", "w-7/12", "w-1/3"];

/** Baris kerangka di dalam <tbody> selama data tabel dimuat. */
export function TableSkeleton({ rows = 5, cols }: { rows?: number; cols: number }) {
  return (
    <>
      <tr className="sr-only"><td role="status">Memuat data…</td></tr>
      {Array.from({ length: rows }, (_, r) => (
        <tr key={r} className="border-t border-slate-100">
          {Array.from({ length: cols }, (_, c) => (
            <td key={c} className="px-4 py-3.5">
              <Skeleton className={`h-3.5 ${WIDTHS[(r + c) % WIDTHS.length]} ${c === cols - 1 ? "ml-auto" : ""}`} />
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}

/** Kerangka halaman: judul, deretan kartu, dan satu panel. */
export function PageSkeleton({ cards = 0 }: { cards?: number }) {
  return (
    <div className="space-y-6" role="status" aria-label="Memuat halaman">
      <div className="space-y-2.5">
        <Skeleton className="h-7 w-56" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      {cards > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {Array.from({ length: cards }, (_, i) => (
            <div key={i} className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4">
              <Skeleton className="h-3 w-16" />
              <Skeleton className="h-6 w-12" />
            </div>
          ))}
        </div>
      )}
      <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
        <Skeleton className="h-4 w-40" />
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className={`h-3.5 ${WIDTHS[i]}`} />)}
      </div>
    </div>
  );
}

/** Layar muat penuh dengan logo yang "bernapas", dipakai saat sesi diperiksa. */
export function ScreenLoader({ label = "Menyiapkan ruang kerja" }: { label?: string }) {
  return (
    <div className="grid min-h-screen place-items-center" role="status" aria-label={label}>
      <div className="flex flex-col items-center gap-4">
        <div className="relative grid h-14 w-14 place-items-center">
          <Spinner size={56} className="absolute inset-0 text-brand-600" />
          <span className="animate-breathe grid h-9 w-9 place-items-center rounded-xl bg-brand-700 text-white shadow-lg shadow-brand-700/25">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-5 w-5" aria-hidden>
              <path d="M3 7l9-4 9 4-9 4-9-4z" strokeLinejoin="round" />
              <path d="M3 7v10l9 4 9-4V7M12 11v10" strokeLinejoin="round" />
            </svg>
          </span>
        </div>
        <p className="text-sm font-medium text-slate-500">{label}…</p>
      </div>
    </div>
  );
}

/** Isi tombol saat sedang bekerja: spinner + teks. */
export function Busy({ children }: { children: React.ReactNode }) {
  return (
    <>
      <Spinner size={16} />
      {children}
    </>
  );
}
