// The GEO window: how AI search reads the live site and its code, what is in the way, and what can be sent to an agent.
import { auditing, describe } from '../audit';
import type { ApiGeo, ApiGeoCheck, ApiGeoFinding, ApiGeoReview, ApiGeoRun, ApiGeoStep } from '../engine/client';
import type { WorkspaceState } from '../engine/types';
import { ago, plural } from '../format';
import { CLAUDE, keyWord, missing, providerOf, siteKey } from '../models';
import type { Derived } from './derive';

/** So many findings go into one request: see RequestCreate in backend/app/schemas.py. */
export const MAX_PICKED = 5;

/** The checks, for those that say nothing themselves: what is true when it has passed, and what it is about when it could not be made. */
const CHECK: Record<string, [string, string]> = {
  reachable: ['The site opens', 'Opening the site'], search_bots: ['Search crawlers are let in', 'Search crawlers'],
  indexable: ['Pages may be shown and quoted', 'noindex and nosnippet'], text_in_html: ['The text is there without JavaScript', 'Text without JavaScript'],
  title: ['Every page has a title', 'Titles'], description: ['Every page has a description', 'Descriptions'], translated: ['Titles are translated', 'Titles in other languages'], sitemap: ['The sitemap is in order', 'Sitemap'],
  canonical: ['Canonical addresses are in order', 'Canonical addresses'], language: ['Pages say what language they are in', 'Language of the pages'], json_ld: ['No mistakes in structured data', 'Structured data'],
};
const SEVERITY: Record<ApiGeoFinding['severity'], string> = { blocker: 'Blocker', important: 'Important', nice: 'Nice to have' };
const STATE: Record<ApiGeoFinding['state'], string> = {
  open: '', working: 'An agent is on it', shipping: 'Going live', draft: 'In a draft', merged: 'Merged, but not live yet', published: 'Published, not rechecked',
};
const USE = { training: 'Trains AI models', gemini: 'Trains Gemini and lets it answer from the site' };
const TOLD: [keyof ApiGeoReview['understood'], string][] = [['who', 'Who it is'], ['what', 'What it offers'], ['for_whom', 'For whom'], ['where', 'Where'], ['price', 'Prices']];

export const STEP: Record<ApiGeoStep['id'], [name: string, what: string]> = {
  checks: ['Checks', 'Pass opens the live site'], research: ['Research', 'Claude searches the web as customers do'], review: ['Code review', 'Claude reads the code of the site'],
};

/** “%C3%A9” as “é”. Not with signs that nobody sees: some of them turn the text around, and the address would seem another one. */
function readable(path: string): string {
  const said = decodeURI(path);
  return /[\p{Cf}\p{Cc}]/u.test(said) ? path : said;
}

/** “/menu”, “Home page”. Another site's address stays whole. */
function place(url: string, home: string): string {
  try {
    const at = new URL(url), base = new URL(home);
    if (at.host !== base.host) return url;
    return at.pathname === '/' && !at.search ? 'Home page' : readable(at.pathname) + at.search;
  } catch { return url; }
}

/** “bean.example/lunch”. */
export function short(url: string): string {
  try {
    const at = new URL(url);
    return (at.host.replace(/^www\./, '') + readable(at.pathname) + at.search).replace(/\/$/, '');
  } catch { return url; }
}

export type GeoRow = {
  id: string; title: string; severity: ApiGeoFinding['severity']; level: string; where: string; state: string; /** Work on it is going on. */ busy: boolean;
  /** The request that has it. */ request: string | null;
  why: string; fix: string; /** For the owner to do, not for an agent. */ yours: boolean;
  /** What only the owner knows. An agent can fix it once one of them has an answer. */ ask: string[]; answers: string[]; /** Nobody has answered yet. */ needs: boolean;
  /** No url: there is no such file yet. */ places: { at: string; url: string | null; quote: string }[];
  sources: { url: string; note: string }[];
  /** It can be ticked, or could be if there were not enough already. */ canPick: boolean; picked: boolean; full: boolean;
};

const named = (c: ApiGeoCheck) => ({ key: c.check, name: CHECK[c.check]?.[c.status === 'passed' ? 0 : 1] ?? c.check, note: c.note });
const capital = (text: string) => text[0].toUpperCase() + text.slice(1);

/** Why nothing can be sent right now. `agent`: the Agent window helps. */
export type Hold = { text: string; agent?: true } | null;
function hold(s: WorkspaceState, d: Derived): Hold {
  if (s.load !== 'ready') return { text: s.load === 'loading' ? 'Wait until the chat has loaded' : 'The chat didn’t load. Try it again there first' };
  if (auditing(s.geo)) return { text: 'Fixing waits until the audit is done. The chat works as usual' };
  // The request on screen, or one that goes on in the background.
  if (d.busy || s.requests.some((r) => r.id !== s.openId && ['thinking', 'queued', 'working', 'building', 'deploying'].includes(r.status))) return { text: 'Wait until the current work is done' };
  if (s.geo?.running) return { text: 'Wait until the check is done' };
  return lack(s, s.choice.provider);
}

/** What a provider needs before it can work here. */
function lack(s: WorkspaceState, provider: string): Hold {
  const lacks = missing(s.agent, provider);
  if (lacks === 'file') return { text: 'The agent isn’t set up for this site yet', agent: true };
  if (lacks === 'key') return { text: (providerOf(s.catalogue, provider)?.name ?? 'The agent') + ' has no working ' + keyWord(siteKey(s.agent, provider)?.auth) + ' yet', agent: true };
  return null;
}

/** Why no audit can be started. Another provider's key does not help: so far only Claude can do it. */
function closed(s: WorkspaceState): Hold {
  // Who pays and who can read along is not known yet either.
  if (!s.agent) return { text: s.agentError || 'Wait until Pass has looked at the repository' };
  const lacks = lack(s, CLAUDE);
  const other = s.agent?.providers.some((p) => p.id !== CLAUDE && p.ready);
  return lacks && other ? { text: 'So far a full audit works only with Claude, and ' + (lacks.text.startsWith('The agent') ? 'it isn’t set up here' : 'it has no working key here'), agent: true } : lacks;
}

/** What an audit has done, in numbers from its log. */
const counts = (r: NonNullable<ApiGeo['research']>) => [r.searches + (r.searches === 1 ? ' search' : ' searches'), plural(r.pages, 'page') + ' opened', plural(r.competitors.length, 'competitor')];

function headline(run: ApiGeoRun | null, open: number, host: string, report: { checked: string | null }) {
  if (run?.status === 'running') return run.stopping ? 'Stopping the audit' : 'Auditing ' + host;
  if (run?.status === 'failed') return 'The audit didn’t finish';
  if (run?.status === 'stopped') return 'The audit was stopped';
  return report.checked ?? (open ? plural(open, 'thing') + ' to fix' : 'Nothing to fix');
}

export function geoView(s: WorkspaceState, d: Derived) {
  const { geo } = s;
  const { scan = null, review = null, research = null } = geo ?? {};
  // An audit that has failed and can't be repeated any more is history. What it has given is still there.
  const past = !!geo?.run && ['failed', 'stopped'].includes(geo.run.status) && !geo.run.can_retry;
  const run = past ? null : geo?.run ?? null;
  const going = auditing(geo);
  const base = { site: s.siteId, host: s.siteHost, geo, waits: s.geoError, running: !!geo?.running && !going, going, error: geo?.error ?? null, closed: closed(s) };
  if (!scan && !review && !research && !run) return { ...base, report: null };

  const all = [...(review?.findings ?? []), ...(scan?.findings ?? [])];
  const coded = new Set(review?.findings.map((f) => f.id));
  const free = all.filter((f) => f.can_fix);
  const chosen = free.filter((f) => s.geoPicked.includes(f.id)).slice(0, MAX_PICKED);
  const row = (f: ApiGeoFinding): GeoRow => {
    const places = f.places.map((p) => ({ at: p.file ?? place(p.url ?? '', scan?.address ?? ''), url: p.url, quote: p.quote }));
    return {
      id: f.id, title: f.title, severity: f.severity, level: SEVERITY[f.severity], state: f.state === 'published' && coded.has(f.id) ? 'Published. The next full audit looks again' : STATE[f.state], busy: f.state === 'working' || f.state === 'shipping', request: f.request_id,
      where: places[0] ? places[0].at + (places.length > 1 ? ' and ' + (places.length - 1) + ' more' : '') : '',
      why: f.why, fix: f.fix, yours: f.fixable_by === 'owner', places, sources: f.evidence,
      ask: f.ask, answers: f.answers, needs: f.fixable_by === 'needs_facts' && f.state === 'open' && !f.answers.some(Boolean),
      canPick: f.can_fix, picked: chosen.includes(f), full: chosen.length === MAX_PICKED && !chosen.includes(f),
    };
  };
  const passed = scan?.checks.filter((c) => c.status === 'passed').map(named) ?? [];
  const unknown = scan?.checks.filter((c) => c.status === 'unknown') ?? [];
  /** The site itself did not open, so the other checks have nothing to say. */
  const shut = !!scan && scan.checks.some((c) => c.check === 'reachable' && c.status !== 'passed') && unknown.length >= scan.checks.length - 1;
  const held = hold(s, d);
  const when = scan ? 'checked ' + ago(Date.parse(scan.checked_at), s.now) : '';
  /** There has been more than a check of the live site. */
  const audited = !!(run || review || research);
  const open = all.filter((f) => f.state === 'open').length;
  const checked = audited || !scan ? null : shut ? 'The site didn’t open' : passed.length + ' of ' + scan.checks.length + ' checks passed';
  const looked = run?.steps.find((x) => x.id === 'research');
  /** The research on screen is of this audit. */
  const own = !!research && (!looked || looked.state === 'done');
  const made = own ? research.made_at : review?.made_at ?? research?.made_at;
  const sub = run && run.status !== 'done' ? ['started ' + ago(Date.parse(run.created_at), s.now)]
    : audited ? [...(own ? counts(research) : []), ...(made ? [ago(Date.parse(made), s.now)] : []), ...(past ? ['the last audit didn’t finish'] : [])]
    : [...(shut || !scan ? [] : [plural(scan.pages, 'page')]), when];
  return {
    ...base,
    report: {
      audited, title: headline(run, open, s.siteHost, { checked }),
      sub: capital(sub.join(' · ')), when: when && capital(when),
      run: run && {
        ...run, steps: run.steps.map((x) => ({ ...x, name: STEP[x.id][0], what: STEP[x.id][1] })),
        /** Once all is well, the numbers say it. */ shown: run.status !== 'done' || run.steps.some((x) => x.state === 'skipped'),
        /** Something below is from before: its step has yet to come to an end. */
        older: run.steps.some((x) => x.state !== 'done' && ((x.id === 'research' && research) || (x.id === 'review' && review))),
      },
      /** Where to look the work up: this audit's own run, if there is one already. */ link: run ? run.run_url : research?.run_url ?? review?.run_url ?? null,
      /** The code is not that of the site. */ warning: geo?.warning ?? null,
      review: review && {
        rows: review.findings.map(row), summary: review.summary, leftOut: review.left_out,
        told: TOLD.map(([key, name]) => ({ key, name, text: review.understood[key] })),
        when: 'Code as it was ' + ago(Date.parse(review.made_at), s.now) + ', commit ' + review.commit.slice(0, 7),
      },
      research: research && { ...research, who: describe({ country: research.country, language: research.language, market: research.market_said }) },
      /** There is something to read, and to save as a file. */ some: !!(scan || review || research),
      rows: scan?.findings.map(row) ?? [], passed,
      unknown: (shut ? unknown.filter((c) => c.check === 'reachable') : unknown).map(named),
      clear: !all.length && !unknown.length,
      /** Nothing is known at all, and this is why. */
      closed: shut && !scan?.findings.length ? unknown.find((c) => c.check === 'reachable')?.note ?? '' : null,
      bots: scan?.bots.map((b) => ({ name: b.name, use: USE[b.use], allowed: b.allowed })) ?? [],
      /** There is something that an agent can do, now or after the audit. */
      canFix: free.length > 0 || (going && all.some((f) => f.state === 'open' && f.fixable_by !== 'owner' && (f.fixable_by !== 'needs_facts' || f.answers.some(Boolean)))),
      picked: chosen.map((f) => f.id),
      /** What the chat shows. The agent gets everything about the findings from the backend. */
      request: 'Fix ' + plural(chosen.length, 'GEO finding') + ': ' + chosen.map((f) => f.title).join('; '),
      hold: held,
      note: held?.text ?? (chosen.length === MAX_PICKED && free.length > MAX_PICKED ? 'Up to ' + MAX_PICKED + ' at a time' : chosen.length ? (d.reviewing ? 'Starts a new request. The draft on screen stays in the history' : 'Starts a new request. You approve the draft before it goes live') : 'Choose what the agent should fix'),
    },
  };
}

export type GeoReport = NonNullable<ReturnType<typeof geoView>['report']>;
