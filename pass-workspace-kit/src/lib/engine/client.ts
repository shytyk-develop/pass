import type { Catalogue, Choice } from '../models';
import { setSession, type ApiUser } from '../session';

// HTTP client for the Pass API (backend/). The browser calls this site's own /api, and next.config.ts
// forwards it to the API, so that the sign-in cookie belongs to this site.
const API = '/api';

/** Shapes of backend/app/schemas.py. */
export type ApiStatus = 'thinking' | 'queued' | 'working' | 'building' | 'review' | 'deploying' | 'live' | 'failed' | 'stopped' | 'unchanged';
export type ApiEvent = { id: string; ts: string; source: string; level: string; text: string };
/** Who worked on it. No model: from before it could be chosen. */
export type ApiRun = { provider: string; model: string | null; effort: string | null };
export type ApiRequest = {
  id: string;
  text: string;
  status: ApiStatus;
  branch: string | null;
  preview_url: string | null;
  pr_number: number | null;
  /** The latest run on GitHub. */
  run_url: string | null;
  /** Oldest first: the request itself, then every change to its draft. */
  runs: ApiRun[];
  /** Stopped by the user, but GitHub has not confirmed yet that the run is over. */
  stopping: boolean;
  /** Goes back to a version, without an agent. */
  restore: boolean;
  /** In the default branch. It is live only once the site was built with it. */
  merged: boolean;
  /** The GEO findings that it is to fix. */
  finding_ids: string[];
  created_at: string;
  events: ApiEvent[];
};

/** A failure worth showing in the chat as is. */
export class ApiError extends Error {
  /** `code`: a refusal that Pass explains itself, and that the screen may handle in its own way. `head`: what the site is now. */
  constructor(message: string, readonly code?: string, readonly head?: string) { super(message); }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } });
  } catch {
    throw new ApiError('Can’t reach the Pass API.');
  }
  if (res.status === 401) {
    setSession({ status: 'out' }); // never signed in, expired, or signed out in another tab
    throw new ApiError('You are signed out. Sign in and try again.');
  }
  if (!res.ok) {
    let detail = res.statusText;
    let code: string | undefined, head: string | undefined;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
      else if (Array.isArray(body?.detail)) detail = body.detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join('; ');
      else if (typeof body?.detail?.message === 'string') { detail = body.detail.message; code = body.detail.code; head = body.detail.head; }
    } catch { /* not JSON */ }
    throw new ApiError(code ? detail : 'Pass API ' + res.status + (detail ? ' · ' + detail : ''), code, head);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

/** A line of the site's history, without the events. */
export type ApiSummary = Pick<ApiRequest, 'id' | 'text' | 'status' | 'stopping' | 'restore' | 'merged' | 'created_at'> & {
  updated_at: string;
  /** Its number, if it went live, and where the hosting keeps that version. */
  version: number | null; view_url: string | null;
  /** Merged after the version that visitors see, but the site was not built with it. */
  not_built: boolean;
  /** Who made the draft, or works on the first one. Null when no agent has a part in it. */
  provider: string | null; model: string | null;
};
/** How the draft in review and the site go together. `head` is what the site is now. */
export type ApiDraft = { changed: boolean; conflict: boolean; head: string };
/** What going back to a version undoes. `commits` did not come from Pass; `complete` is false when they can't be told. */
export type ApiRestorePlan = {
  name: string; head: string; undoes: number[]; not_built: string[];
  commits: { sha: string; title: string; author: string | null; url: string }[]; more_commits: number; complete: boolean;
};
export type ApiSite = {
  id: string; repo: string; github_repo_id: number; installation_id: number; default_branch: string; production_url: string | null;
};
export type ApiRepo = {
  id: number; installation_id: number; full_name: string; private: boolean; default_branch: string; homepage: string | null; can_write: boolean;
  language: string | null; pushed_at: string | null;
  /** What Pass has found in its files, see src/lib/stacks.ts. `is_site` is null while that is unknown. */
  stack: string | null; is_site: boolean | null;
  /** The sha of its own icon. */
  icon: string | null;
};
export type ApiRepos = { repos: ApiRepo[]; install_url: string | null };
/** The key of a provider on one site. `auth`: which of its keys. `problem`: why it is needed again, when a run found that out. */
export type ApiSiteKey = { id: string; auth: string; ready: boolean; problem: 'missing' | 'rejected' | null };
/**
 * The agents in the site's own GitHub Actions. `changed`: the user has edited Pass's file, and Pass asks before it
 * replaces that. `blocked`: GitHub does not let Pass merge its pull request. `ready`: one provider has a key.
 */
export type ApiAgent = {
  state: 'not_connected' | 'changed' | 'blocked' | 'needs_token' | 'ready';
  providers: ApiSiteKey[];
  /** The pull request that Pass could not merge, and GitHub's reason right after a try. */
  pr_number: number | null; pr_url: string | null; reason: string | null;
  /** Anyone can read the repository, and with it the tasks and logs of the runs. */
  public: boolean;
};
/** An empty production_url means that the site has no address. */
export type SiteInput = { installation_id: number; repo_id: number; production_url: string };

/** A problem of the live site. Titles, addresses and quotes come from the site: plain text only. */
export type ApiGeoFinding = {
  id: string; check: string; severity: 'blocker' | 'important' | 'nice'; title: string;
  places: { url: string; quote: string }[]; why: string; fix: string;
  /** `owner`: no change to the site's files would help. */
  fixable_by: 'agent' | 'needs_facts' | 'owner';
  /** What became of it. `merged`: but the site was not built with it. `published`: but not checked since. */
  state: 'open' | 'working' | 'shipping' | 'draft' | 'merged' | 'published';
  /** The request that has it. */
  request_id: string | null;
  can_fix: boolean;
};
export type ApiGeoCheck = { check: string; status: 'passed' | 'failed' | 'unknown'; /** Why it is unknown, or what else there is to say. */ note: string };
/** How AI search reads the live site, as the last check found it. */
export type ApiGeo = {
  address: string | null; running: boolean;
  /** Why the last check gave nothing. */
  error: string | null;
  scan: {
    checked_at: string; address: string; pages: number; checks: ApiGeoCheck[]; findings: ApiGeoFinding[];
    /** Crawlers that are not about search: whether to let them in is up to the owner. */
    bots: { name: string; use: 'training' | 'gemini'; allowed: boolean }[];
  } | null;
};

export type ApiFileChange = { filename: string; additions: number; deletions: number; patch: string | null; /** It decides how the site is built. */ build: boolean };

export const client = {
  me: () => call<ApiUser>('/auth/me'),
  logout: () => call<void>('/auth/logout', { method: 'POST' }),
  /** `stacks` also reads what each one is built with, which can take seconds. */
  getRepos: (stacks: boolean) => call<ApiRepos>('/github/repos' + (stacks ? '?stacks=true' : '')),
  getSites: () => call<ApiSite[]>('/sites'),
  connectSite: (site: SiteInput) => call<ApiSite>('/sites', { method: 'POST', body: JSON.stringify(site) }),
  deleteSite: (id: string) => call<void>('/sites/' + encodeURIComponent(id), { method: 'DELETE' }),
  /** Every provider, model and effort level there is. */
  getCatalogue: () => call<Catalogue>('/agents'),
  getAgent: (siteId: string) => call<ApiAgent>('/sites/' + encodeURIComponent(siteId) + '/agent'),
  enableAgent: (siteId: string) => call<ApiAgent>('/sites/' + encodeURIComponent(siteId) + '/agent', { method: 'POST' }),
  replaceAgentFile: (siteId: string) => call<ApiAgent>('/sites/' + encodeURIComponent(siteId) + '/agent?replace=true', { method: 'POST' }),
  /** Says that the secret is there. The secret itself never goes to Pass. */
  confirmKey: (siteId: string, key: { provider: string; auth: string }) => call<ApiAgent>('/sites/' + encodeURIComponent(siteId) + '/agent/confirm', { method: 'POST', body: JSON.stringify(key) }),
  listRequests: (siteId: string) => call<ApiSummary[]>('/requests?site_id=' + encodeURIComponent(siteId)),
  /** `findings`: ids of what the last GEO check found and this is to fix. */
  createRequest: (siteId: string, text: string, choice: Choice, findings: string[] = []) => call<ApiRequest>('/requests', { method: 'POST', body: JSON.stringify({ site_id: siteId, text, ...choice, ...(findings.length ? { finding_ids: findings } : {}) }) }),
  getRequest: (id: string) => call<ApiRequest>('/requests/' + encodeURIComponent(id)),
  getDraft: (id: string) => call<ApiDraft>('/requests/' + encodeURIComponent(id) + '/draft'),
  /** `seen`: the site that the person knows of, when it has changed since the preview. */
  approveRequest: (id: string, seen?: string) => call<ApiRequest>('/requests/' + encodeURIComponent(id) + '/approve', { method: 'POST', body: JSON.stringify({ seen: seen ?? null }) }),
  /** `update`: make the draft again on the site as it is now. */
  reviseRequest: (id: string, text: string, choice: Choice, update: boolean) => call<ApiRequest>('/requests/' + encodeURIComponent(id) + '/revise', { method: 'POST', body: JSON.stringify({ text, ...choice, update }) }),
  /** `to`: the request of the version; null is the site as it was before Pass. */
  planRestore: (siteId: string, to: string | null) => call<ApiRestorePlan>('/sites/' + encodeURIComponent(siteId) + '/restore' + (to ? '?to=' + encodeURIComponent(to) : '')),
  restore: (siteId: string, to: string | null, head: string) => call<ApiRequest>('/sites/' + encodeURIComponent(siteId) + '/restore', { method: 'POST', body: JSON.stringify({ to, head }) }),
  stopRequest: (id: string) => call<ApiRequest>('/requests/' + encodeURIComponent(id) + '/stop', { method: 'POST' }),
  getGeo: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo'),
  /** Read the live site now. It goes on in the backend: ask getGeo while `running`. */
  checkGeo: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/check', { method: 'POST' }),
  getChanges: (id: string) => call<ApiFileChange[]>('/requests/' + encodeURIComponent(id) + '/changes'),
};
