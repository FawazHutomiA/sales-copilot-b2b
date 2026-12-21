/** Error dari API, dengan kode status HTTP (0 jika server tidak bisa dihubungi). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly errors: RowError[] = []) {
    super(message);
  }
}

/** Kesalahan per baris dari import CSV. */
export type RowError = { row: number; message: string };

/** Panggil API; melempar ApiError dengan pesan dari server jika gagal. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      // x-niaga: server menolak permintaan perubahan tanpa header ini (perlindungan CSRF).
      headers: { "x-niaga": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Server tidak bisa dihubungi.", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const message = typeof data?.detail === "string" ? data.detail : "Terjadi kesalahan. Coba lagi.";
    throw new ApiError(message, data ? response.status : 0, Array.isArray(data?.errors) ? data.errors : []);
  }
  return data as T;
}

export type Role = "owner" | "manager" | "sales";

export type Me = {
  id: string;
  name: string;
  email: string;
  role: Role;
  tenant: { id: string; name: string; plan: "free" | "pro" };
  permissions: string[];
};

export type Member = {
  id: string;
  name: string;
  email: string;
  role: Role;
  disabled: boolean;
  region: string | null;
};

export type Overview = {
  counts: { products: number; customers: number; regions: number; invoices: number; members: number };
  settings: {
    sales_discount_max: number;
    manager_discount_max: number;
    min_margin_pct: number;
    quote_valid_days: number;
  } | null;
  price_tiers: { name: string; min_qty: number; discount_pct: number }[];
};

export const ROLE_LABEL: Record<Role, string> = { owner: "Owner", manager: "Manajer", sales: "Sales" };

export type Product = {
  id: number;
  sku: string;
  name: string;
  category: string;
  unit: string;
  unit_content: string;
  cost_price: number | null;
  base_price: number;
  stock: number;
  active: boolean;
};

export type Customer = { id: number; name: string; type: string; city: string; region: string; sales_name: string };

export type CheckStatus = "ok" | "approval" | "rejected";

export type PricedLine = {
  product_id: number;
  sku: string;
  name: string;
  unit: string;
  unit_content: string;
  qty: number;
  base_price: number;
  tier_name: string | null;
  tier_discount_pct: number;
  tier_price?: number;
  extra_discount_pct: number;
  unit_price: number;
  line_total: number;
  unit_cost?: number;
  margin_pct?: number;
  min_unit_price?: number;
  status: CheckStatus;
  reason: string;
};

export type Preview = {
  customer: { id: number; name: string };
  lines: PricedLine[];
  summary: { gross_total: number; discount_total: number; total: number; margin_pct?: number | null; status: CheckStatus };
  needs_approval: boolean;
  valid_days: number;
};

export type QuoteSummary = {
  id: number;
  number: string;
  status: "draft" | "pending_approval" | "approved" | "rejected" | "sent" | "expired";
  check_status: CheckStatus;
  needs_approval: boolean;
  customer: { id: number; name: string; type?: string; city?: string };
  sales: { id: string; name: string };
  note: string;
  valid_until: string;
  gross_total: number;
  discount_total: number;
  total: number;
  created_at: string;
  can_edit: boolean;
};

export type Quote = QuoteSummary & { lines: PricedLine[]; margin_pct?: number };

const rupiahFormat = new Intl.NumberFormat("id-ID");
export const rupiah = (value: number) => `Rp${rupiahFormat.format(value)}`;
export const formatNumber = (value: number) => rupiahFormat.format(value);
export const formatPct = (value: number) => value.toLocaleString("id-ID", { maximumFractionDigits: 2 });
export const formatDate = (iso: string) =>
  new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });

export const QUOTE_STATUS: Record<QuoteSummary["status"], string> = {
  draft: "Draf",
  pending_approval: "Menunggu persetujuan",
  approved: "Disetujui",
  rejected: "Ditolak",
  sent: "Terkirim",
  expired: "Kedaluwarsa",
};

export type ChatProposal = Preview & {
  id: string;
  can_save: boolean;
  stock_warnings: string[];
  saved_quote?: { id: number; number: string };
};

export type ChatMessage =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; proposal?: ChatProposal }
  | { role: "event"; text: string; quote?: { id: number; number: string } };

export type ChatThread = {
  id: number;
  title: string;
  messages: ChatMessage[];
  proposal_id: string | null;
  updated_at: string;
};

export type ChatThreadSummary = { id: number; title: string; updated_at: string };
