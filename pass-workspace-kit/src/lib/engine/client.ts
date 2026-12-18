import { API_URL } from '../config';

// HTTP client for the Pass API (backend/).

/** Shapes of backend/app/schemas.py. */
export type ApiStatus = 'thinking' | 'working' | 'building' | 'review' | 'deploying' | 'live' | 'failed' | 'stopped';
export type ApiEvent = { id: string; ts: string; source: string; level: string; text: string };
export type ApiRequest = {
  id: string;
  text: string;
  status: ApiStatus;
  branch: string | null;
  preview_url: string | null;
  pr_number: number | null;
  created_at: string;
  events: ApiEvent[];
};

/** A failure worth showing in the chat as is. */
export class ApiError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } });
  } catch {
    throw new ApiError('Can’t reach the Pass API at ' + API_URL + '.');
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
      else if (Array.isArray(body?.detail)) detail = body.detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join('; ');
    } catch { /* not JSON */ }
    throw new ApiError('Pass API ' + res.status + (detail ? ' · ' + detail : ''));
  }
  return res.json() as Promise<T>;
}

export type ApiFileChange = { filename: string; additions: number; deletions: number; patch: string | null };

export const client = {
  createRequest: (text: string) => call<ApiRequest>('/requests', { method: 'POST', body: JSON.stringify({ text }) }),
  getRequest: (id: string) => call<ApiRequest>('/requests/' + encodeURIComponent(id)),
  approveRequest: (id: string) => call<ApiRequest>('/requests/' + encodeURIComponent(id) + '/approve', { method: 'POST' }),
  getChanges: (id: string) => call<ApiFileChange[]>('/requests/' + encodeURIComponent(id) + '/changes'),
};
