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

/** A problem of the live site or of its code. Titles, addresses and quotes come from others: plain text only. */
export type ApiGeoFinding = {
  id: string; check: string; severity: 'blocker' | 'important' | 'nice'; title: string;
  /** `file`: found in the code, and `url` leads to it on GitHub. No url: there is no such file yet. */
  places: { url: string | null; file: string | null; quote: string }[]; why: string; fix: string;
  /** `owner`: no change to the site's files would help. */
  fixable_by: 'agent' | 'needs_facts' | 'owner';
  /** What only the owner knows, and what they have said to it, in the same order. No answers: not asked yet. */
  ask: string[]; answers: string[];
  evidence: { url: string; note: string }[];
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
  /** The pages that a running check has read so far, in their order. */ opening: string[]; /** And how many it is still going to read. */ left: number;
  /** Why the last check gave nothing. */
  error: string | null;
  scan: {
    checked_at: string; address: string; pages: number; /** What it has read. Empty: an older check does not say. */ opened: string[]; checks: ApiGeoCheck[]; findings: ApiGeoFinding[];
    /** Crawlers that are not about search: whether to let them in is up to the owner. */
    bots: { name: string; use: 'training' | 'gemini'; allowed: boolean }[];
  } | null;
  /** Who the customers are. Not `known`: a guess from the site itself, which may be empty. */
  customers: Customers & { known: boolean };
  /** The repository is not the source of this site, so nothing is said about the code. */ warning: string | null;
  run: ApiGeoRun | null;
  /** The latest of each. They can be from two audits. */
  research: ApiGeoResearch | null;
  review: ApiGeoReview | null;
  google: ApiGoogle | null;
  /** Google and AI assistants are asked through the owner's account at Olostep. `ready`: the owner said that the key is there. */
  olostep: { ready: boolean; problem: 'missing' | 'rejected' | null; secret: string; /** At most, with the questions that there are now. */ audit_credits: number; answers_credits: number };
  /** What these customers would ask. Empty: nobody has written any yet. */ questions: ApiQuestion[];
  /** What the site goes by. Not `confirmed`: an agent suggests it, and it counts for nothing. null: there are no customers yet. An older server does not say. */ names?: { names: string[]; confirmed: boolean } | null;
  /** The latest look at what AI assistants answer. */ answers: ApiAnswers | null;
  /** What the owner has called not relevant. An older server knows nothing of it. */ hidden?: ApiGeoFinding[];
};
/** `query`: what is searched for in Google. */
export type ApiQuestion = { id: string; text: string; query: string; /** It asks for the site by its name, and is counted apart. */ by_name: boolean };
/** What Olostep itself has said. `unknown`: for so many batches it has said nothing. */
export type ApiSpent = { known: number; unknown: number };
export type ApiGoogle = {
  made_at: string; country: string; language: string; credits: ApiSpent;
  searches: {
    text: string; query: string; by_name: boolean; state: 'found' | 'nothing' | 'failed'; why: string | null; /** Not from the customers' country. */ approximate: boolean;
    /** Among so many results the site was looked for, and so many more had no address. */ looked: number | null; hidden: number | null;
    /** null: not among those that were looked at. */ place: { position: number; url: string } | null; /** Hosts. */ above: string[];
  }[];
};
/** `absent`: the site is not in the answer. `not_shown`: Google has no overview for this question. */
export type ApiSaid = 'cited' | 'named' | 'absent' | 'not_shown' | 'failed' | 'stopped' | 'waiting';
export type ApiEngine = {
  id: string; name: string; state: 'waiting' | 'ready' | 'failed' | 'gone' | 'stopped'; why: string | null; asked_at: string | null; seconds: number | null;
  /** null: Olostep has not said. */ credits: number | null; /** After Stop: taken back, under way, answered already. */ canceled: number | null; running: number | null; done: number | null;
};
/** One question and one assistant. `before`: the last time, for the same question, assistant and country. */
export type ApiCell = {
  question: string; engine: string; status: ApiSaid; why: string | null; asked_at: string | null; /** It looked at the site, cited or not. */ in_sources: boolean | null;
  /** Only a hint, and not counted: a name like the site's is in the answer. */ similar: boolean | null; before: { status: ApiSaid; at: string } | null;
  // An older server says nothing of these, and counts by the address alone.
  /** The confirmed name that makes it `named`. Several: it has one of them, and nobody can tell which. */ names?: string[]; /** It is further down than the text that is kept. */ below?: boolean;
  /** The question has this already, and the answer only repeats it. */ repeats?: 'name' | 'address' | null; /** Only a part of it is kept, and a name may be in the rest. */ unsure?: boolean;
};
/** With the answer itself. Strangers wrote it: plain text only. */
export type ApiCellText = ApiCell & {
  text: string | null; cut: boolean | null; searched: boolean | null; sources: { url: string; title: string; cited: boolean; /** Its host in `cited_sites`. null: the own site. An older server does not say. */ site?: string | null }[]; more_sources: number | null; hidden: number | null;
};
export type ApiCount = { cited: number; named: number; /** Answers that came. */ of: number };
/** A site that the answers cite, and in how many of them: an answer counts once. Its pages come with the answers themselves. */
export type ApiCitedSite = { host: string; kind: 'competitor' | 'place' | 'other'; answers: number; questions: string[]; engines: string[] };
export type ApiAnswers = {
  id: string; status: 'running' | 'done' | 'failed' | 'stopped'; stopping: boolean; error: string | null; asked_at: string;
  /** Nothing happens until then. */ next_look: string | null; country: string; language: string; run_url: string | null;
  questions: { id: string; text: string; by_name: boolean; /** From 1, the same in the report as a file. null: it asks for the name, and comes last. An older server does not say. */ number?: number | null }[]; engines: ApiEngine[]; answers: ApiCell[];
  /** By which it is counted, besides the address: the owner has confirmed them. */ names?: string[];
  /** Without the question about the name. */ total: ApiCount; /** That one alone. null: it was not asked. */ by_name: ApiCount | null;
  /** Then and now, over the answers that are there both times. */ compared: { before: ApiCount; now: ApiCount; changed: number; since: string; until: string } | null;
  /** Those that come up most first. But for the own one: `total.cited`. An older server has neither this nor the next one. */ cited_sites?: ApiCitedSite[];
  /** Sources that are not among them, cited or not: without an address, and without room for them. */ cited_left_out?: { hidden: number; more: number };
  credits: ApiSpent & { limit: number }; can_retry: boolean; /** At most. 0: trying again only reads. */ retry_credits: number;
};
/** Two-letter codes, and the owner's own words about the market. */
export type Customers = { country: string; language: string; market: string; /** What the report is written in. */ report_language: string };
export type ApiGeoStep = {
  /** `questions` and `google`: only with a key of Olostep. */
  id: 'checks' | 'questions' | 'google' | 'research' | 'review'; state: 'waiting' | 'running' | 'done' | 'failed' | 'skipped' | 'stopped';
  /** GitHub's own times. */
  started_at: string | null; finished_at: string | null; error: string | null;
};
/** The latest full audit, whatever became of it. */
export type ApiGeoRun = {
  id: string; status: 'running' | 'done' | 'failed' | 'stopped'; stopping: boolean; created_at: string; error: string | null;
  steps: ApiGeoStep[]; run_url: string | null; provider: string; model: string; effort: string | null; can_retry: boolean;
  /** What trying again takes at Olostep, at most. */ retry_credits: number;
  /** For Google. null: Olostep has no part in this audit. */ credits: (ApiSpent & { limit: number }) | null;
};
/** What one source has said to one question. `urls`: whom it names. */
export type ApiGeoAnswer = { source: string; status: 'named' | 'not_named' | 'no_answer'; urls: string[] };
export type ApiGeoResearch = {
  /** Who was asked: ids of providers, and `google` for Google's own results. */ sources: string[];
  made_at: string; run_url: string | null; country: string; language: string; market_said: string; summary: string;
  market: { offer: string | null; customers: string | null; place: string | null; language: string };
  /** Null: the log of the searches does not bear out what was said. */ found_by_name: { status: 'found' | 'not_found' | 'other'; note: string; url: string | null; /** `google`, or the provider whose agent has looked. An older server does not say. */ source?: string } | null;
  questions: {
    text: string; intent: string; searches: string[]; site_answers: 'yes' | 'partly' | 'no'; missing: string | null; /** The site itself came up. */ site_in_results: boolean;
    /** People who search this want something else than the site offers. */ other_wish: boolean;
    /** One from each source, in their order. */ answers: ApiGeoAnswer[];
    /** From the log of the run, not from the agent: whether it came up for this question, and whether the page was opened. */
    who_answers: { url: string; why: string; in_results: boolean; opened: boolean; /** It serves these customers where they are. null: an older report does not say. */ local: boolean | null }[];
  }[];
  /** For how many of the questions the site came up. */
  site_in_results: number;
  competitors: { name: string; url: string; strengths: { text: string; url: string }[]; opened: boolean }[];
  phrases: { text: string; seen_at: string[]; on_site: boolean }[];
  places_to_be_listed: {
    name: string; url: string; why: string;
    /** What one can have there, and the page that says so. An older research or server does not say. */ how?: { kind: 'profile' | 'listing'; what: string; url: string } | null;
  }[];
  searches: number; queries: number; pages: number;
  /** What the workflow itself has to say about how much was done. */
  note: string | null;
};
export type ApiGeoReview = {
  made_at: string; run_url: string | null; commit: string; summary: string;
  /** null: the site does not say it. */
  understood: Record<'who' | 'what' | 'for_whom' | 'where' | 'price', string | null>;
  questions_to_test: string[]; /** Findings that did not hold: Pass has checked their quotes and sources. */ left_out: number; findings: ApiGeoFinding[];
};

export type ApiFileChange = { filename: string; additions: number; deletions: number; patch: string | null; /** It decides how the site is built. */ build: boolean };

/** The report as a file: a link, so that the browser saves it itself. */
export const reportUrl = (siteId: string, kind: 'json' | 'md') => API + '/sites/' + encodeURIComponent(siteId) + '/geo/report.' + kind;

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
  /** A full audit with the owner's Claude. It goes on in the backend: ask getGeo while `run` is running. */
  startAudit: (siteId: string, customers: Customers & { olostep: boolean }, choice: Choice) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/audit', { method: 'POST', body: JSON.stringify({ ...customers, ...choice }) }),
  stopAudit: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/audit/stop', { method: 'POST' }),
  retryAudit: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/audit/retry', { method: 'POST' }),
  /** The owner says that the key of Olostep is in the repository's secrets. Pass never sees it. */
  sayOlostep: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/olostep', { method: 'PUT', body: JSON.stringify({ ready: true }) }),
  /** The whole list as it is to be. Without an id it is a new question. */
  saveQuestions: (siteId: string, questions: { id?: string; text: string; query: string }[]) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/questions', { method: 'PUT', body: JSON.stringify({ questions }) }),
  /** What the site goes by, the whole list. The last answers are counted anew, and nobody is asked again. */
  confirmNames: (siteId: string, names: string[]) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/names', { method: 'PUT', body: JSON.stringify({ names }) }),
  /** The answers word for word: getGeo leaves them out. */
  getAnswers: (siteId: string) => call<ApiCellText[]>('/sites/' + encodeURIComponent(siteId) + '/geo/answers'),
  /** Ask the assistants again, or go on. `credits`: the limit that the person has seen. */
  checkAnswers: (siteId: string, credits: number) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/answers', { method: 'POST', body: JSON.stringify({ credits }) }),
  retryAnswers: (siteId: string, credits: number) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/answers/retry', { method: 'POST', body: JSON.stringify({ credits }) }),
  stopAnswers: (siteId: string) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/answers/stop', { method: 'POST' }),
  answerFinding: (siteId: string, id: string, answers: string[]) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/findings/' + encodeURIComponent(id) + '/answers', { method: 'PUT', body: JSON.stringify({ answers }) }),
  /** It is not relevant, or it is after all. */
  hideFinding: (siteId: string, id: string, hidden: boolean) => call<ApiGeo>('/sites/' + encodeURIComponent(siteId) + '/geo/findings/' + encodeURIComponent(id) + '/hidden', { method: 'PUT', body: JSON.stringify({ hidden }) }),
  getChanges: (id: string) => call<ApiFileChange[]>('/requests/' + encodeURIComponent(id) + '/changes'),
};
