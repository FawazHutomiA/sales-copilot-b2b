/** Error dari API, dengan kode status HTTP (0 jika server tidak bisa dihubungi). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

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
    throw new ApiError(message, data ? response.status : 0);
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
