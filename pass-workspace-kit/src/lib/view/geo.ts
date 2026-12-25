// The GEO window: how AI search reads the live site, what is in the way, and what can be sent to an agent.
import type { ApiGeoCheck, ApiGeoFinding } from '../engine/client';
import type { WorkspaceState } from '../engine/types';
import { ago, plural } from '../format';
import { keyWord, missing, providerOf, siteKey } from '../models';
import type { Derived } from './derive';

/** So many findings go into one request: see RequestCreate in backend/app/schemas.py. */
export const MAX_PICKED = 5;

/** The ten checks, for those that say nothing themselves: what is true when it has passed, and what it is about when it could not be made. */
const CHECK: Record<string, [string, string]> = {
  reachable: ['The site opens', 'Opening the site'], search_bots: ['Search crawlers are let in', 'Search crawlers'],
  indexable: ['Pages may be shown and quoted', 'noindex and nosnippet'], text_in_html: ['The text is there without JavaScript', 'Text without JavaScript'],
  title: ['Every page has a title', 'Titles'], description: ['Every page has a description', 'Descriptions'], sitemap: ['The sitemap is in order', 'Sitemap'],
  canonical: ['Canonical addresses are in order', 'Canonical addresses'], language: ['Pages say what language they are in', 'Language of the pages'], json_ld: ['No mistakes in structured data', 'Structured data'],
};
const SEVERITY: Record<ApiGeoFinding['severity'], string> = { blocker: 'Blocker', important: 'Important', nice: 'Nice to have' };
const STATE: Record<ApiGeoFinding['state'], string> = {
  open: '', working: 'An agent is on it', shipping: 'Going live', draft: 'In a draft', merged: 'Merged, but not live yet', published: 'Published, not rechecked',
};
const USE = { training: 'Trains AI models', gemini: 'Trains Gemini and lets it answer from the site' };

/** “/menu”, “Home page”. Another site's address stays whole. */
function place(url: string, home: string): string {
  try {
    const at = new URL(url), base = new URL(home);
    if (at.host !== base.host) return url;
    return at.pathname === '/' && !at.search ? 'Home page' : decodeURI(at.pathname) + at.search;
  } catch { return url; }
}

export type GeoRow = {
  id: string; title: string; severity: ApiGeoFinding['severity']; level: string; where: string; state: string; /** Work on it is going on. */ busy: boolean;
  /** The request that has it. */ request: string | null;
  why: string; fix: string; /** For the owner to do, not for an agent. */ yours: boolean;
  places: { at: string; url: string; quote: string }[];
  /** It can be ticked, or could be if there were not enough already. */ canPick: boolean; picked: boolean; full: boolean;
};

const named = (c: ApiGeoCheck) => ({ key: c.check, name: CHECK[c.check]?.[c.status === 'passed' ? 0 : 1] ?? c.check, note: c.note });

/** Why nothing can be sent right now. `agent`: the Agent window helps. */
function hold(s: WorkspaceState, d: Derived): { text: string; agent?: true } | null {
  if (s.load !== 'ready') return { text: s.load === 'loading' ? 'Wait until the chat has loaded' : 'The chat didn’t load. Try it again there first' };
  // The request on screen, or one that goes on in the background.
  if (d.busy || s.requests.some((r) => r.id !== s.openId && ['thinking', 'queued', 'working', 'building', 'deploying'].includes(r.status))) return { text: 'Wait until the current work is done' };
  if (s.geo?.running) return { text: 'Wait until the check is done' };
  const lacks = missing(s.agent, s.choice.provider);
  if (lacks === 'file') return { text: 'The agent isn’t set up for this site yet', agent: true };
  if (lacks === 'key') return { text: (providerOf(s.catalogue, s.choice.provider)?.name ?? 'The agent') + ' has no working ' + keyWord(siteKey(s.agent, s.choice.provider)?.auth) + ' yet', agent: true };
  return null;
}

export function geoView(s: WorkspaceState, d: Derived) {
  const { geo } = s;
  const scan = geo?.scan;
  const base = { site: s.siteId, host: s.siteHost, geo, waits: s.geoError, running: !!geo?.running, error: geo?.error ?? null };
  if (!scan) return { ...base, report: null };

  const free = scan.findings.filter((f) => f.can_fix);
  const chosen = free.filter((f) => s.geoPicked.includes(f.id)).slice(0, MAX_PICKED);
  const rows: GeoRow[] = scan.findings.map((f) => ({
    id: f.id, title: f.title, severity: f.severity, level: SEVERITY[f.severity], state: STATE[f.state], busy: f.state === 'working' || f.state === 'shipping', request: f.request_id,
    where: f.places[0] ? place(f.places[0].url, scan.address) + (f.places.length > 1 ? ' and ' + (f.places.length - 1) + ' more' : '') : '',
    why: f.why, fix: f.fix, yours: f.fixable_by === 'owner',
    places: f.places.map((p) => ({ at: place(p.url, scan.address), url: p.url, quote: p.quote })),
    canPick: f.can_fix, picked: chosen.includes(f), full: chosen.length === MAX_PICKED && !chosen.includes(f),
  }));
  const passed = scan.checks.filter((c) => c.status === 'passed').map(named);
  const unknown = scan.checks.filter((c) => c.status === 'unknown');
  /** The site itself did not open, so the other checks have nothing to say. */
  const shut = scan.checks.some((c) => c.check === 'reachable' && c.status !== 'passed') && unknown.length >= scan.checks.length - 1;
  const held = hold(s, d);
  const when = 'checked ' + ago(Date.parse(scan.checked_at), s.now);
  return {
    ...base,
    report: {
      title: shut ? 'The site didn’t open' : passed.length + ' of ' + scan.checks.length + ' checks passed',
      sub: [...(shut ? [] : [plural(scan.pages, 'page')]), when].join(' · '),
      when: when[0].toUpperCase() + when.slice(1),
      rows, passed,
      unknown: (shut ? unknown.filter((c) => c.check === 'reachable') : unknown).map(named),
      clear: !rows.length && !unknown.length,
      /** Nothing is known at all, and this is why. */
      closed: shut && !rows.length ? unknown.find((c) => c.check === 'reachable')?.note ?? '' : null,
      bots: scan.bots.map((b) => ({ name: b.name, use: USE[b.use], allowed: b.allowed })),
      /** There is something that an agent can do. */
      canFix: free.length > 0,
      picked: chosen.map((f) => f.id),
      /** What the chat shows. The agent gets everything about the findings from the backend. */
      request: 'Fix ' + plural(chosen.length, 'GEO finding') + ': ' + chosen.map((f) => f.title).join('; '),
      hold: held,
      note: held?.text ?? (chosen.length === MAX_PICKED && free.length > MAX_PICKED ? 'Up to ' + MAX_PICKED + ' at a time' : chosen.length ? (d.reviewing ? 'Starts a new request. The draft on screen stays in the history' : 'Starts a new request. You approve the draft before it goes live') : 'Choose what the agent should fix'),
    },
  };
}

export type GeoReport = NonNullable<ReturnType<typeof geoView>['report']>;
