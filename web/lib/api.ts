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
  price_tiers: PriceTier[];
  /** Langkah persiapan untuk owner; null jika bukan owner, selesai, atau disembunyikan. */
  onboarding: Record<"template" | "products" | "rules" | "team" | "customers", boolean> | null;
};

export type PriceTier = { name: string; min_qty: number; discount_pct: number };
export type Rules = { sales_discount_max: number; manager_discount_max: number; min_margin_pct: number; quote_valid_days: number };
export type Term = { id: number; term: string; meaning: string };
export type IndustryTemplate = { key: string; name: string; description: string; rules: Rules; tiers: PriceTier[]; glossary_count: number };

/** Pengaturan perusahaan (khusus owner). */
export type Settings = {
  company: { name: string; industry: string; template_applied: boolean };
  rules: Rules;
  tiers: PriceTier[];
  glossary: Term[];
  glossary_max: number;
  below_margin: { tier: string; count: number; examples: string[] }[];
  templates: IndustryTemplate[];
  /** Ada setelah aturan disimpan: jumlah penawaran terbuka yang statusnya berubah. */
  quotes_rechecked?: number;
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
  submitted_at: string | null;
  submit_note: string;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string;
  sent_at: string | null;
  viewed_at: string | null;
  share_path?: string;
  can_edit: boolean;
  can_delete: boolean;
  can_submit: boolean;
  can_decide: boolean;
  can_share: boolean;
};

export type QuoteEvent = {
  action: "quote.created" | "quote.updated" | "quote.revised" | "quote.submitted" | "quote.finalized"
    | "quote.approved" | "quote.rejected" | "quote.shared" | "quote.viewed";
  user: string | null;
  at: string;
  note: string;
  changes: { position: number; product: string; from: number; to: number }[];
};

export type Quote = QuoteSummary & { lines: (PricedLine & { position: number })[]; margin_pct?: number; history: QuoteEvent[] };

export type ApprovalItem = QuoteSummary & {
  margin_pct: number | null;
  max_discount_pct: number;
  line_count: number;
  customer_history: { invoices: number; total: number; last_invoice: string | null };
};

/** Penawaran seperti yang dilihat pelanggan lewat link. */
export type PublicQuote = {
  company: string;
  number: string;
  status: "sent" | "expired";
  valid_until: string;
  approved_at: string | null;
  customer: { name: string; city: string | null };
  sales: { name: string; email: string };
  note: string;
  gross_total: number;
  discount_total: number;
  total: number;
  lines: Pick<PricedLine, "sku" | "name" | "unit" | "unit_content" | "qty" | "base_price" | "tier_name"
    | "tier_discount_pct" | "extra_discount_pct" | "unit_price" | "line_total">[];
};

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
  | { role: "assistant"; text: string; proposal?: ChatProposal; results?: AnalyticsResult[] }
  | { role: "event"; text: string; quote?: { id: number; number: string } };

export type ChatThread = {
  id: number;
  title: string;
  messages: ChatMessage[];
  proposal_id: string | null;
  updated_at: string;
};

export type ChatThreadSummary = { id: number; title: string; updated_at: string };

/** Hasil satu query analitik yang ditampilkan sebagai tabel dan grafik. */
export type AnalyticsResult = {
  title: string;
  sql: string;
  columns: string[];
  rows: (string | number | null)[][];
  row_count: number;
  chart: { type: "bar" | "line"; x: string; y: string } | null;
};

export type Dashboard = {
  month: string | null;
  pipeline: Partial<Record<QuoteSummary["status"], { count: number; total: number }>>;
  kpi?: { revenue: number; revenue_previous: number; margin_pct: number | null; invoices: number; target: number | null; target_pct: number | null };
  monthly?: { month: string; revenue: number; margin: number }[];
  regions?: { region: string; revenue: number }[];
  sales?: { name: string; actual: number; target: number | null }[];
  top_products?: { name: string; category: string; qty: number; unit: string; revenue: number }[];
};

/** Sisa jatah pesan agent bulan ini. */
export type Quota = { used: number; limit: number; resets_on: string };

export type UsageRow = { messages: number; input_tokens: number; output_tokens: number; cost_usd: number };

/** Paket dan pemakaian LLM (khusus owner). */
export type Usage = {
  plan: Me["tenant"]["plan"];
  plans: { key: Me["tenant"]["plan"]; name: string; messages: number; members: number }[];
  month: string;
  resets_on: string;
  messages: { used: number; limit: number };
  members: { used: number; limit: number };
  totals: { calls: number; failed_calls: number; input_tokens: number; output_tokens: number; cost_usd: number; avg_latency_ms: number };
  features: (UsageRow & { key: "quote_agent" | "analytics" })[];
  users: (UsageRow & { name: string; role: Role })[];
  daily: { date: string; messages: number }[];
  months: (UsageRow & { key: string })[];
};
