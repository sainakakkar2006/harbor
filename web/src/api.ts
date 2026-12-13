// Small fetch wrapper for Harbor's API. The session lives in an HttpOnly
// cookie, so this file never sees or stores it.

export type SignupMode = 'off' | 'invite' | 'open' | 'closed';

export type Config = {
  signup_mode: SignupMode;
  terms_version: string;
  min_password: number;
  operator: string;
  contact_email: string;
  model_provider: string | null;
  monthly_cap: number;
};

export type Me = {id: number; email: string; created_at: number; monthly_used: number};

export type ApiKey = {
  id: number;
  name: string;
  prefix: string;
  created_at: number;
  last_used_at: number | null;
  revoked: boolean;
};

export type NewKey = {id: number; name: string; prefix: string; key: string};

export type Stats = {
  total_assessments: number;
  referrals_issued: number;
  avg_latency_ms: number;
  by_risk_level: Record<string, number>;
  daily: Array<{date: string; assessments: number; referrals: number}>;
};

export type Report = {
  tenant: string;
  year: number;
  total_assessments: number;
  crisis_referral_notifications_issued: number;
  assessments_by_risk_level: Record<string, number>;
  assessments_by_engine: Record<string, number>;
  detection_protocol: string;
};

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function api<T>(path: string, init: {method?: string; body?: unknown} = {}): Promise<T> {
  const hasBody = init.body !== undefined;
  const res = await fetch(path, {
    method: init.method ?? (hasBody ? 'POST' : 'GET'),
    headers: hasBody ? {'Content-Type': 'application/json'} : {},
    body: hasBody ? JSON.stringify(init.body) : undefined,
    credentials: 'same-origin',
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = (data as {detail?: unknown} | null)?.detail;
    let code = 'error';
    let message = `Something went wrong (error ${res.status}). Please try again.`;
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      const d = detail as {error?: string; message?: string; hint?: string};
      code = d.error ?? code;
      message = d.message ?? d.hint ?? message;
    } else if (typeof detail === 'string') {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = 'Please check the fields and try again.';
    }
    throw new ApiError(res.status, code, message);
  }
  return data as T;
}

export function formatDate(ts: number | null): string {
  if (!ts) return 'Never';
  return new Date(ts * 1000).toLocaleDateString(undefined, {year: 'numeric', month: 'short', day: 'numeric'});
}
