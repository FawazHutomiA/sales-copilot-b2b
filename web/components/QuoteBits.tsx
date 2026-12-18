import { QUOTE_STATUS, type CheckStatus, type QuoteSummary } from "@/lib/api";

/** Hasil pemeriksaan aturan untuk satu baris atau seluruh penawaran. */
export function CheckBadge({ status, reason, approver = false }: { status: CheckStatus; reason?: string; approver?: boolean }) {
  if (status === "ok") return null;
  // Owner dan manajer boleh memberi diskon sampai batas manajer tanpa persetujuan.
  if (status === "approval" && approver) {
    reason = reason?.replace(", perlu persetujuan manajer.", "; masih dalam wewenang Anda.");
  }
  const style = status === "rejected" ? "bg-red-50 text-red-700 ring-red-200"
    : approver ? "bg-slate-50 text-slate-700 ring-slate-200" : "bg-amber-50 text-amber-800 ring-amber-200";
  const label = status === "rejected" ? "Ditolak" : approver ? "Di atas batas sales" : "Perlu persetujuan";
  return (
    <span className={`inline-block rounded-lg px-2 py-1 text-xs leading-snug ring-1 ${style}`}>
      <b className="font-semibold whitespace-nowrap">{label}</b>
      {reason && <> · {reason}</>}
    </span>
  );
}

export function StatusBadge({ status }: { status: QuoteSummary["status"] }) {
  const style: Record<QuoteSummary["status"], string> = {
    draft: "bg-slate-100 text-slate-700",
    pending_approval: "bg-amber-50 text-amber-800",
    approved: "bg-brand-50 text-brand-800",
    rejected: "bg-red-50 text-red-700",
    sent: "bg-sky-50 text-sky-800",
    expired: "bg-slate-100 text-slate-500",
  };
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${style[status]}`}>{QUOTE_STATUS[status]}</span>;
}
