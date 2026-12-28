// The GEO window: how AI search reads the live site and its code, what is in the way, and what can be sent to an agent.
import { auditing, auditor, describe, endOf } from '../audit';
import type { ApiGeo, ApiGeoAnswer, ApiGeoFinding, ApiGeoResearch, ApiGeoReview, ApiGeoRun, ApiGeoStep, ApiGoogle } from '../engine/client';
import type { WorkspaceState } from '../engine/types';
import { ago, plural } from '../format';
import { CLAUDE, keyWord, missing, providerOf, siteKey, sourceName } from '../models';
import { current, filesOf, hostOf, isPast, isReading, ownOf, readable, ROWS, stepOf, type Act, type RowId } from './acts';
import { answersView, type Verdict } from './answers';
import { byName } from './by-name';
import { checkName } from './checks';
import type { Derived } from './derive';

/** So many findings go into one request: see RequestCreate in backend/app/schemas.py. */
export const MAX_PICKED = 5;
/** Lines from below in the drawing, at most. With more pages, each line stands for several. */
const PAGE_LINES = 8;
/** Other sites that the drawing names, at most: those that come up most. The rest is one line. */
const LEADERS = 4;

const SEVERITY: Record<ApiGeoFinding['severity'], string> = { blocker: 'Blocker', important: 'Important', nice: 'Nice to have' };
const WEIGHT: ApiGeoFinding['severity'][] = ['blocker', 'important', 'nice'];
const USE = { training: 'trains AI models', gemini: 'trains Gemini and lets it answer from the site' };
const TOLD: [keyof ApiGeoReview['understood'], string][] = [['who', 'Who it is'], ['what', 'What it offers'], ['for_whom', 'For whom'], ['where', 'Where'], ['price', 'Prices']];
/** A row while it is worked on, and afterwards. */
const NAME: Record<RowId, [now: string, then: string]> = {
  site: ['Opening the site', 'Site'], access: ['Checking access', 'Access'], questions: ['Asking questions', 'Questions'],
  competitors: ['Comparing with others', 'Competitors'], code: ['Reading the code', 'Code'], fix: ['Writing fixes', 'What to fix'],
  answers: ['Asking AI assistants', 'AI answers'],
};

/** “/menu”, “Home page”. Another site's address stays whole. */
function place(url: string, home: string): string {
  try {
    const at = new URL(url), base = new URL(home);
    if (at.host !== base.host) return url;
    return at.pathname === '/' && !at.search ? 'Home page' : readable(at.pathname) + at.search;
  } catch { return url; }
}

/** `need`: it waits for the person. The order is that of the list. */
export type FindingKind = 'need' | 'ready' | 'agent' | 'draft' | 'done';
const KINDS: FindingKind[] = ['need', 'ready', 'agent', 'draft', 'done'];
export type GeoRow = {
  id: string; title: string; kind: FindingKind; status: string; level: string; where: string;
  /** The request that has it. */ request: string | null;
  why: string; fix: string; /** For the owner to do, not for an agent. */ yours: boolean;
  /** What only the owner knows. An agent can fix it once one of them has an answer. */ ask: string[]; answers: string[];
  /** No url: there is no such file yet. */ places: { at: string; url: string | null; quote: string }[];
  sources: { url: string; note: string }[];
  /** It can be ticked, or could be if there were not enough already. */ canPick: boolean; picked: boolean; full: boolean;
  /** It is in a draft, and can be given to an agent once more. */ again: boolean;
  /** The owner can call it not relevant. */ canHide: boolean;
};

/** What has become of it, as far as it is not open any more. */
const AFTER: Record<Exclude<ApiGeoFinding['state'], 'open'>, [FindingKind, string]> = {
  working: ['agent', 'Agent is on it'], shipping: ['agent', 'Going live'], draft: ['draft', 'Preview ready'], merged: ['draft', 'Merged, not live yet'], published: ['done', 'Published'],
};
function kindOf(f: ApiGeoFinding): [FindingKind, string] {
  if (f.state !== 'open') return AFTER[f.state];
  if (f.fixable_by === 'owner') return ['need', 'Yours to do'];
  if (f.fixable_by === 'needs_facts' && !f.answers.some(Boolean)) return ['need', plural(f.ask.length, 'answer') + ' needed'];
  return ['ready', 'Ready'];
}

/** Why nothing can be sent right now. `agent`: the Agent window helps. */
export type Hold = { text: string; agent?: true } | null;
function hold(s: WorkspaceState, d: Derived, findings: ApiGeoFinding[]): Hold {
  if (s.load !== 'ready') return { text: s.load === 'loading' ? 'Wait until the chat has loaded' : 'The chat didn’t load. Try it again there first' };
  if (auditing(s.geo)) return { text: 'Fixing waits until the audit is done' };
  // The request on screen, or one that goes on in the background.
  if (d.busy || s.requests.some((r) => r.id !== s.openId && ['thinking', 'queued', 'working', 'building', 'deploying'].includes(r.status))) {
    return { text: findings.some((f) => f.state === 'working') ? 'Agent is working' : 'Wait until the current work is done' };
  }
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

/** One source and one question. `busy`: it is being told right now. */
export type MarkState = 'wait' | 'busy' | 'unnamed' | 'named' | 'lost';
const MARK: Record<ApiGeoAnswer['status'], MarkState> = { named: 'named', not_named: 'unnamed', no_answer: 'lost' };
export type Question = ApiGeoResearch['questions'][number] & { key: string; marks: { id: string; state: MarkState }[]; /** For a screen reader. */ said: string; now: boolean; seen: boolean; /** Whom the answers name besides the site, as far as they are on screen. */ others: string[]; own: boolean; /** What Google itself has shown for it. */ google: ApiGoogle['searches'][number] | null };

/** `warn`: the person should look at it. `skip`: it was left out, for a reason. */
export type RowState = 'wait' | 'run' | 'ok' | 'warn' | 'skip';
export type RowVM = {
  id: RowId; name: string; state: RowState; right: string; /** The text on the right asks for something. */ asks: boolean;
  /** It is worked on since then, and nothing else is known about how far it is. */ since: number | null;
  /** Why it did not get to its end. */ reason: string | null; /** What failed can be repeated: `credits` is the most that this may take. */ retry: { what: 'audit' | 'answers'; credits: number } | null;
  /** The report is whole without it. */ side: boolean;
  /** What is in it is from an audit before. */ older: boolean;
};

export type SourceVM = { id: string; name: string; state: 'idle' | 'busy' | 'lost' };
/** A site, and in how many answers it is named. */
export type Named = { host: string; count: number };
export type Way = { questions: number[]; hosts: string[]; /** Some that are not among the leaders. */ rest: boolean; own: boolean };
export type SchemeVM = {
  /** No audit yet, so there is only the drawing. */ idle: boolean; progress: number;
  sources: SourceVM[]; /** The one that the label is about. */ at: number | null; label: string; tone: 'idle' | 'busy' | 'lost';
  /** All that are named so far, those that come up most first. */ named: Named[]; own: number;
  /** Lines for the leaders, as many as there will be. */ leaders: number; /** One more for all the others. */ rest: boolean; /** The leaders in the end: the drawing keeps room for their names. */ names: string[];
  /** What is behind the line of the others can be opened. */ opens: boolean;
  questions: number; question: number | null;
  /** The lines from below: how much of each has been read, from 0 to 1. */ pages: number[]; /** So many pages are behind them. */ ofPages: number; /** They are being read. */ opening: boolean;
  /** Those that are busy are at work right now, and nothing has come back yet. */ asking: boolean;
  /** What belongs to a question or to a finding. */ way: (id: string) => Way | null;
};

/** The rows that say why a step has failed. Each step has one. */
const TRIES: Record<ApiGeoStep['id'], RowId> = { checks: 'site', questions: 'questions', google: 'questions', research: 'questions', review: 'code' };
/** What belongs to the row with the questions, one after the other. The first two only with a key of Olostep. */
const STAGES: { id: ApiGeoStep['id']; name: string; now: string; sub: string }[] = [
  { id: 'questions', name: 'Questions', now: 'Writing the questions', sub: 'What your customers would ask, from the text of the site' },
  { id: 'google', name: 'Google', now: 'Asking Google', sub: 'Where your site stands, and who is above it' },
  { id: 'research', name: 'Research', now: NAME.questions[0], sub: '' },
];
export type Stage = { id: string; name: string; state: RowState; since: number | null; right: string };
const STAGE: Record<ApiGeoStep['state'], RowState> = { waiting: 'wait', running: 'run', done: 'ok', failed: 'warn', skipped: 'skip', stopped: 'skip' };
/** One question, whatever its capital letters and signs: `asked` in backend/app/geo/olostep.py. */
const words = (text: string) => (text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).join(' ');
const asked = (step: ApiGeoStep | undefined) => step?.state === 'running';
const unfinished = (step: ApiGeoStep | undefined) => !!step && ['failed', 'stopped', 'skipped'].includes(step.state);

/** Which row is worked on. When lines are still to be told, it is that of the next one. */
function activeRow(geo: ApiGeo, acts: Act[], shown: number): RowId | null {
  if (shown < acts.length) return acts[shown].row;
  if (!geo.run) return geo.running ? 'site' : null;
  if (geo.run.status !== 'running') return null;
  const open = geo.run.steps.find((x) => x.state === 'waiting' || x.state === 'running');
  if (!open) return 'fix';
  return open.id === 'checks' && ownOf(geo).scan && !isReading(geo) ? 'access' : TRIES[open.id];
}

/** The other sites in these answers. Those that come up most are first, and of two that do as often, the one that was named first. */
function namedIn(answers: ApiGeoAnswer[], own: string): Named[] {
  const all = new Map<string, number>();
  for (const a of answers) for (const host of new Set(a.urls.map(hostOf))) if (host !== own) all.set(host, (all.get(host) ?? 0) + 1);
  return [...all].map(([host, count]) => ({ host, count })).sort((a, b) => b.count - a.count);
}

/** The lines for so many pages, with how much of each has been read. */
function linesOf(read: number, all: number): number[] {
  const lines = Math.min(PAGE_LINES, all);
  return Array.from({ length: lines }, (_, i) => Math.min(1, Math.max(0, (read * lines) / all - i)));
}

const took = (ms: number) => (ms < 60_000 ? Math.max(1, Math.round(ms / 1000)) + ' s' : ms < 3_600_000 ? Math.round(ms / 60_000) + ' min' : (ms / 3_600_000).toFixed(1) + ' h');

/** What the chat says once it is over. */
function summary(run: ApiGeoRun, failed: RowVM | undefined, research: ApiGeoResearch | null, rows: GeoRow[], heard: Verdict | null): string {
  const n = (kind: FindingKind) => rows.filter((r) => r.kind === kind).length;
  const said: string[] = [];
  if (run.status === 'stopped') said.push('The audit was stopped. What was ready is kept.');
  else if (failed?.reason && run.status === 'done') said.push(failed.name + ' was skipped. ' + failed.reason.replace(/\.?$/, '.'));
  else if (failed?.reason) said.push('The audit didn’t finish. ' + failed.name + ': ' + failed.reason.replace(/\.?$/, '.'));
  const google = run.steps.find((x) => x.id === 'google' && x.state === 'failed') ?? run.steps.find((x) => x.id === 'questions' && x.state === 'failed');
  if (google?.error && run.status === 'done') said.push('Google has given nothing. ' + google.error.replace(/\.?$/, '.'));
  // Once AI assistants are asked, only they say what they say. The search on the web is in the row with the questions.
  if (heard) said.push(...heard.said);
  else if (research?.questions.length) said.push(research.site_in_results ? 'AI search names you in ' + research.site_in_results + ' of ' + plural(research.questions.length, 'question') + '.' : 'AI search doesn’t name you yet.');
  const facts = rows.filter((r) => r.kind === 'need' && !r.yours).length, yours = n('need') - facts;
  const left = [
    facts && facts + (facts === 1 ? ' fix needs' : ' fixes need') + ' facts only you know', yours && yours + (yours === 1 ? ' is' : ' are') + ' yours to do',
    n('ready') && n('ready') + (n('ready') === 1 ? ' is' : ' are') + ' ready for the agent', n('done') && n('done') + (n('done') === 1 ? ' is' : ' are') + ' already live',
  ].filter(Boolean).join(', ');
  if (left) said.push(left[0].toUpperCase() + left.slice(1) + '.');
  else if (!rows.length && run.status === 'done') said.push('Nothing to fix.');
  return said.join(' ');
}

/** `shown`: so many of the lines are on screen, see lib/play.ts. */
export function geoView(s: WorkspaceState, d: Derived, acts: Act[], shown: number) {
  const geo = current(s.geo);
  const going = auditing(geo);
  const nameOf = (id: string) => sourceName(s.catalogue, id);
  const base = { /** Who will be asked. */ asks: [auditor(s).provider], site: s.siteId, host: s.siteHost, geo, waits: s.geoError, running: !!geo?.running && !going, going, error: geo?.error ?? null, closed: closed(s) };
  const run = geo?.run ?? null;
  const reading = !!geo && !run && geo.running;
  if (!geo || (!geo.scan && !geo.review && !geo.research && !geo.google && !geo.answers && !run && !reading)) return { ...base, report: null };

  const own = ownOf(geo);
  const active = activeRow(geo, acts, shown);
  const busy = active !== null;
  /** Lines of a row that are on screen. */
  const told = (row: RowId) => acts.slice(0, shown).filter((a) => a.row === row).length;
  // While an audit goes on, only what it has given itself. Afterwards also what there is from before.
  const scan = (busy && !own.scan) || reading ? null : geo.scan;
  const research = busy && !own.research ? null : geo.research;
  const review = busy && !own.review ? null : geo.review;
  const google = busy && !own.google ? null : geo.google;
  const stages = STAGES.map((x) => ({ ...x, step: stepOf(geo, x.id) })).filter((x) => x.step);
  /** The one of them that is worked on, or comes next. */
  const stage = stages.find((x) => x.step?.state === 'running') ?? stages.find((x) => x.step?.state === 'waiting');
  const [checks, asking, code] = [stepOf(geo, 'checks'), stepOf(geo, 'research'), stepOf(geo, 'review')];
  /** There is more than a check of the live site. */
  const audited = !!(run || review || research || geo.google || geo.answers);
  const playing = shown < acts.length;

  // Findings.
  const every = [...(review?.findings ?? []), ...(scan?.findings ?? [])];
  const free = every.filter((f) => f.can_fix && f.state === 'open');
  const chosen = (s.geoPicked ? free.filter((f) => s.geoPicked?.includes(f.id)) : free).slice(0, MAX_PICKED);
  const rowOf = (f: ApiGeoFinding): GeoRow & { weight: number } => {
    const [kind, status] = kindOf(f);
    const places = f.places.map((p) => ({ at: p.file ?? place(p.url ?? '', scan?.address ?? ''), url: p.url, quote: p.quote }));
    const more = places.length > 1 ? ' +' + (places.length - 1) : '';
    return {
      id: f.id, title: f.title, kind, status, level: SEVERITY[f.severity], where: !places[0] ? '' : (f.places[0].file ?? 'On the live site') + more, request: f.request_id,
      why: f.why, fix: f.fix, yours: f.fixable_by === 'owner', ask: f.ask, answers: f.answers, places, sources: f.evidence,
      canPick: f.can_fix && f.state === 'open', picked: chosen.includes(f), full: chosen.length === MAX_PICKED && !chosen.includes(f), again: f.can_fix && f.state === 'draft', canHide: !!geo.hidden && !busy && f.state === 'open',
      weight: KINDS.indexOf(kind) * 10 + WEIGHT.indexOf(f.severity),
    };
  };
  const rows = every.map(rowOf).sort((a, b) => a.weight - b.weight);
  const findings = busy ? rows.slice(0, told('fix')) : rows;
  const need = findings.filter((r) => r.kind === 'need').length, ready = findings.filter((r) => r.kind === 'ready').length;

  // Questions, and who answers them.
  const googled = stepOf(geo, 'google');
  const sources = research?.sources ?? (run ? [run.provider, ...(googled && !['failed', 'skipped'].includes(googled.state) ? ['google'] : [])] : base.asks);
  const asks = acts.filter((a) => a.row === 'questions');
  const heard = own.research && playing ? asks.slice(0, told('questions')) : null; // null: all of them
  const isHeard = (at: number, source: string) => !heard || heard.some((a) => a.at === at && a.source === source);
  const next = active === 'questions' && playing ? acts[shown] : null;
  const last = active === 'questions' && playing && shown > 0 && acts[shown - 1].row === 'questions' ? acts[shown - 1] : null;
  const questions = research?.questions.map((q, at): Question => {
    const marks = q.answers.map((a) => ({ id: a.source, state: isHeard(at, a.source) ? MARK[a.status] : next?.at === at && next.source === a.source ? 'busy' as const : 'wait' as const }));
    const named = marks.filter((m) => m.state === 'named').length;
    const told = q.answers.filter((a) => isHeard(at, a.source));
    return { ...q, google: google?.searches.find((x) => words(x.text) === words(q.text)) ?? null, key: 'q' + at, others: namedIn(told, hostOf(geo.address ?? '')).map((n) => n.host), own: told.some((a) => a.status === 'named'), marks, now: next?.at === at, seen: marks.some((m) => m.state !== 'wait'), said: named + ' of ' + plural(marks.length, 'source') + (named === 1 ? ' names' : ' name') + ' the site' };
  }) ?? [];
  const answers = research?.questions.flatMap((q) => q.answers) ?? [];
  const seen = research?.questions.flatMap((q, at) => q.answers.filter((a) => isHeard(at, a.source))) ?? [];

  // Rows.
  const checked = scan?.checks ?? [];
  const passed = checked.filter((c) => c.status === 'passed').length;
  const door = checked.find((c) => c.check === 'reachable');
  /** The site itself did not open, so the other checks have nothing to say. */
  const shut = !!door && door.status !== 'passed' && checked.filter((c) => c.status === 'unknown').length >= checked.length - 1;
  const opened = acts.filter((a) => a.row === 'site').slice(0, busy ? told('site') : undefined);
  const pages = shut ? 0 : busy ? opened.length : scan?.opened.length || scan?.pages || 0;
  const facts = review ? TOLD.filter(([key]) => !review.understood[key]).length : 0;
  const found = research?.site_in_results ?? 0, total = research?.questions.length ?? 0;
  /** Why Google was not asked, or not for everything. The report is there all the same. */
  const lacking = [stepOf(geo, 'questions'), googled].find((x) => x?.state === 'failed') ?? null;
  /** Google has answered in this audit, but not to every search. */
  const missed = run?.can_retry && run.steps.some((x) => x.id === 'google' && x.state === 'done') ? google?.searches.filter((x) => x.state === 'failed').length ?? 0 : 0;
  const of: Record<Exclude<RowId, 'answers'>, Partial<RowVM>> = {
    site: { state: shut || checks?.state === 'failed' ? 'warn' : checks?.state === 'stopped' ? 'skip' : 'ok', asks: shut || checks?.state === 'failed', right: shut ? 'Didn’t open' : !busy && facts ? plural(facts, 'fact') + ' missing' : pages ? plural(pages, 'page') : '', reason: checks?.error ?? (shut ? door?.note || null : null) },
    access: { state: !scan || shut ? 'skip' : passed === checked.length ? 'ok' : 'warn', right: !scan || shut ? '' : (active === 'access' && playing ? told('access') : passed) + ' of ' + checked.length },
    questions: {
      state: unfinished(asking) ? (asking?.state === 'stopped' ? 'skip' : 'warn') : total && found === total ? 'ok' : 'warn', asks: asking?.state === 'failed', reason: asking?.error ?? (lacking?.error ? 'Google: ' + lacking.error : missed ? 'Google gave no results for ' + plural(missed, 'question') + ' because of an error' : null), side: !asking?.error,
      older: !!research && !own.research,
      right: next ? next.at + 1 + ' of ' + total : unfinished(asking) ? OVER[asking?.state as keyof typeof OVER] : research ? (total ? 'Found in ' + found + ' of ' + total : 'Nothing asked') : '',
    },
    competitors: { state: research ? 'ok' : 'skip', right: research ? (active === 'competitors' && playing ? told('competitors') : research.competitors.length) + ' found' : '', older: !!research && !own.research },
    code: {
      state: geo.warning || unfinished(code) ? (code?.state === 'stopped' ? 'skip' : 'warn') : review ? 'ok' : 'skip', asks: !!geo.warning || code?.state === 'failed', reason: geo.warning ?? code?.error ?? null, older: !!review && !own.review,
      right: geo.warning ? 'Skipped' : unfinished(code) ? OVER[code?.state as keyof typeof OVER] : review ? review.commit.slice(0, 7) : '',
    },
    fix: {
      // Without the code nobody can say that there is nothing to fix.
      state: need || ready ? 'warn' : findings.length || review ? 'ok' : 'skip', asks: need > 0,
      right: need ? need + (need === 1 ? ' needs you' : ' need you') : ready ? ready + ' ready' : findings.length ? findings.every((r) => r.kind === 'done') ? findings.length + ' published' : findings.filter((r) => r.kind !== 'done').length + ' in work' : busy || !review ? '' : 'Nothing to fix',
    },
  };
  const step: Partial<Record<RowId, ApiGeoStep>> = { site: checks, access: checks, questions: stage?.step ?? asking, competitors: asking, code };
  const order: RowId[] = !audited ? ['site', 'access'] : busy || !rows.length ? ROWS : ['fix', ...ROWS.filter((r) => r !== 'fix')];
  /** The first one that has not come to its end: trying again does the ones after it too. */
  // Without Google the research has gone on. So the review alone is repeated, and Google only once all else is there.
  const undone = run?.can_retry ? run.steps.filter((x) => ['failed', 'stopped'].includes(x.state)) : [];
  const main = undone.filter((x) => x.id !== 'questions' && x.id !== 'google');
  const failing = main.length === 1 && main[0].id === 'review' ? main[0] : undone[0];
  const broken = failing ? TRIES[failing.id] : missed ? 'questions' as const : undefined;
  /** With a key of Olostep the row of the questions says which part of it goes on. */
  const nameNow = (id: RowId) => (id === 'questions' && stages.length > 1 && !playing ? stage?.now : undefined) ?? NAME[id][0];
  /** Only Google is asked again: the rest of the report is there and can be read. */
  const whole = !playing && active === 'questions' && !!research && !!code && ['done', 'skipped'].includes(code.state);
  const list = order.map((id): RowVM => {
    const row: RowVM = { id, name: NAME[id][1], state: 'wait', right: '', asks: false, since: null, reason: null, retry: null, side: false, older: false };
    const ahead = active ? ROWS.indexOf(id) - ROWS.indexOf(active) : -1;
    if (ahead > 0 && !whole) return row;
    const mine = step[id];
    if (ahead !== 0) return { ...row, ...of[id as keyof typeof of], retry: id === broken ? { what: 'audit', credits: run?.retry_credits ?? 0 } : null };
    // While nothing is told yet, how long it takes is all that is known.
    const blind = !playing && (id === 'questions' || id === 'code');
    return { ...row, name: nameNow(id), state: 'run', right: blind ? '' : of[id as keyof typeof of].right ?? '', since: blind && asked(mine) && mine?.started_at ? Date.parse(mine.started_at) : null };
  });
  const failed = list.find((r) => r.reason && !r.side && r.state === 'warn');
  const said = audited ? answersView(geo, s.now, going) : null;
  // After the questions. While the audit goes on it is the last one: its own steps come one after the other.
  if (said) list.splice(busy ? list.length : list.findIndex((r) => r.id === 'questions') + 1, 0, said.row);

  // The drawing.
  const home = hostOf(geo.address ?? '');
  const inAll = namedIn(answers, home), named = heard ? namedIn(seen, home) : inAll;
  const leaders = Math.min(LEADERS, inAll.length);
  const ofPages = shut ? 0 : isReading(geo) ? geo.opening.length + geo.left : Math.max(pages, acts.filter((a) => a.row === 'site').length);
  const waiting = active === 'questions' && !playing && asked(stage?.step);
  /** Who is asked right now, as long as nothing has come back. */
  const asksNow = (id: string) => waiting && (id === 'google') === (stage?.id === 'google');
  const lost = (id: string) => (own.research || !busy ? seen : []).some((a) => a.source === id && a.status === 'no_answer') || (!busy && asking?.state === 'failed');
  const silent = last && research?.questions[last.at]?.answers.find((a) => a.source === last.source)?.status === 'no_answer';
  /** The one that does the audit reads the code. */
  const reader = run && active === 'code' && !playing && asked(code) ? sources.indexOf(run.provider) : -1;
  const at = silent ? sources.indexOf(last.source ?? '') : next?.source ? sources.indexOf(next.source) : waiting ? Math.max(0, sources.findIndex(asksNow)) : reader >= 0 ? reader : null;
  const part = active === null ? 1 : (ROWS.indexOf(active) + (playing ? told(active) / acts.filter((a) => a.row === active).length : 0)) / (audited ? ROWS.length : 2);
  const scheme: SchemeVM = {
    idle: !busy && !research && !scan, progress: part,
    sources: sources.map((id, i) => ({ id, name: nameOf(id), state: lost(id) ? 'lost' : asksNow(id) || i === at ? 'busy' : 'idle' })),
    at, label: silent ? 'No answer' : at !== null ? nameOf(sources[at]) : plural(sources.length, 'source'), tone: silent ? 'lost' : at !== null ? 'busy' : 'idle',
    named, own: seen.filter((a) => a.status === 'named').length,
    leaders, rest: inAll.length > leaders, names: inAll.slice(0, leaders).map((n) => n.host), opens: !!research && active !== 'questions',
    questions: total, question: next?.at ?? null, pages: linesOf(pages, ofPages), ofPages, opening: active === 'site', asking: waiting || reader >= 0,
    way: (id) => (busy ? null : wayOf(id, research, rows, named.slice(0, leaders).map((n) => n.host), home)),
  };

  const held = hold(s, d, every);
  const stopped = run?.status === 'stopped';
  const made = research?.made_at ?? review?.made_at ?? scan?.checked_at;
  const head = ((): { title: string; sub: string; works: boolean } => {
    if (run?.stopping && going) return { title: 'Stopping the audit', sub: 'What is ready stays', works: true };
    if (active === 'questions' && next && research) return { title: research.questions[next.at].text, sub: 'Question ' + (next.at + 1) + ' of ' + total, works: false };
    if (active) return { title: nameNow(active), sub: subOf(active), works: true };
    const sub = [
      ...(research ? [plural(sources.length, 'source')] : []), ...(pages ? [plural(pages, 'page')] : []), ...(made ? [ago(Date.parse(made), s.now)] : []), ...(isPast(s.geo) ? ['the last audit didn’t finish'] : []),
    ].join(' · ');
    // What has been heard so far, and never more: the others may still name it.
    const verdict = said?.verdict;
    if (verdict && !stopped && run?.status !== 'failed' && (verdict.title || said.going)) return { title: verdict.title || 'The report is ready', sub: verdict.sub || sub, works: false };
    const title = stopped ? 'The audit was stopped' : run?.status === 'failed' ? 'The audit didn’t finish'
      : research && total ? (found ? 'Found in ' + found + ' of ' + plural(total, 'question') : total === 1 ? 'Not found in the one question' : 'Not found in any of ' + total + ' questions')
      : shut ? 'The site didn’t open' : !audited && scan ? passed + ' of ' + scan.checks.length + ' checks passed' : rows.length ? plural(rows.length, 'thing') + ' to fix' : 'Nothing to fix';
    return { title, sub, works: false };
  })();
  function subOf(row: RowId): string {
    const now = playing ? acts[shown].text : '';
    if (row === 'site') return opened.length ? opened[opened.length - 1].text : s.siteHost;
    if (row === 'competitors') return 'What they say that you don’t';
    if (now) return now;
    if (row === 'questions' && waiting && stage?.sub) return stage.sub;
    if (row === 'questions') return waiting ? sources.filter(asksNow).map(nameOf).join(', ') + (sources.filter(asksNow).length === 1 ? ' searches' : ' search') + ' the web as your customers do' : 'Waiting for GitHub Actions to start';
    if (row === 'code') return asked(code) ? 'As it is in the repository' : 'Waiting for GitHub Actions';
    return s.siteHost;
  }

  const end = run && endOf(run);
  return {
    ...base,
    report: {
      audited, busy, active, ...head, run, rows: list,
      /** The row that is open while nobody has chosen one. */ auto: active ?? (rows.length && audited ? 'fix' as const : audited ? null : 'access' as const),
      scheme, findings,
      /** Of a check alone: there is no row for them. */ loose: audited || busy ? [] : findings,
      /** Not relevant, as the owner says. */ hidden: busy ? [] : (geo.hidden ?? []).map(rowOf),
      acts: acts.slice(0, shown), pages: opened, shut,
      checks: checked.map((c, i) => ({ ...c, name: checkName(c.check, c.status === 'passed'), seen: active !== 'access' || !playing || i < told('access') })),
      bots: scan?.bots.map((b) => ({ name: b.name, use: USE[b.use], allowed: b.allowed })) ?? [],
      review: review && {
        summary: review.summary, leftOut: review.left_out, told: TOLD.map(([key, name]) => ({ key, name, text: review.understood[key] })), files: filesOf(review).slice(0, active === 'code' ? told('code') : undefined),
        commit: review.commit.slice(0, 7), when: 'Read ' + ago(Date.parse(review.made_at), s.now) + ' at commit ' + review.commit.slice(0, 7),
      },
      google, answers: said, /** Only with a key of Olostep. */ stages: stages.length > 1 ? stages.map((x): Stage => stageOf(x.name, x.step!, x.id === 'questions' ? geo.questions.length : 0)) : [],
      /** For the audit itself. */ credits: run?.credits ?? null, now: s.now,
      /** The code is not that of the site. */ foreign: !!geo.warning,
      research: research && {
        ...research, byName: byName(google, research), questions, named, answers: seen.length, competitors: active === 'competitors' && playing ? research.competitors.slice(0, told('competitors')) : research.competitors,
        who: describe({ country: research.country, language: research.language, market: research.market_said }), names: sources.map(nameOf),
      },
      /** Where to look the work up. */ link: run ? run.run_url : research?.run_url ?? review?.run_url ?? null,
      picked: chosen.map((f) => f.id), hold: held,
      /** What the chat shows. The agent gets everything about the findings from the backend. */ request: 'Fix: ' + chosen.map((f) => f.title).join('; '),
      note: held && (free.length || held.text === 'Agent is working') ? held.text : chosen.length === MAX_PICKED && free.length > MAX_PICKED ? 'Up to ' + MAX_PICKED + ' at a time'
        : chosen.length ? 'You approve the preview first' : free.length ? 'Choose what to fix' : rows.some((r) => r.kind === 'need' && !r.yours) ? 'Answer a question to start' : '',
      /** The first finding that only the owner can bring on. */ first: rows.find((r) => r.kind === 'need' && !r.yours)?.id ?? null,
      took: run && end ? took(end - Date.parse(run.created_at)) : '', summary: run && !busy ? summary(run, failed, own.research ? research : null, rows, said?.verdict ?? null) : '',
    },
  };
}
function stageOf(name: string, step: ApiGeoStep, count: number): Stage {
  const since = step.state === 'running' && step.started_at ? Date.parse(step.started_at) : null;
  const right = step.state === 'done' ? (count ? String(count) : step.started_at && step.finished_at ? took(Date.parse(step.finished_at) - Date.parse(step.started_at)) : 'Done') : step.state === 'waiting' || step.state === 'running' ? '' : OVER[step.state];
  return { id: step.id, name, state: STAGE[step.state], since, right };
}
const OVER = { failed: 'Not finished', stopped: 'Stopped', skipped: 'Skipped' };

/** Which lines of the drawing belong to a question, or to a finding: the questions whose answers its sources are among. `hosts`: the leaders. */
function wayOf(hot: string, research: ApiGeoResearch | null, rows: GeoRow[], hosts: string[], home: string): Way | null {
  if (!research) return null;
  // A site: where it is named, and nobody else.
  const where = research.questions.flatMap((q, at) => (q.answers.some((a) => a.urls.some((url) => hostOf(url) === hot)) ? [at] : []));
  if (where.length) return { questions: where, hosts: hosts.filter((h) => h === hot), rest: !hosts.includes(hot), own: false };
  const about = rows.find((r) => r.id === hot)?.sources.map((x) => hostOf(x.url));
  const questions = research.questions.flatMap((q, at) => ('q' + at === hot || (about && q.answers.some((a) => a.urls.some((url) => about.includes(hostOf(url))))) ? [at] : []));
  if (!questions.length) return null;
  const answers = questions.flatMap((at) => research.questions[at].answers);
  const named = new Set(namedIn(answers, home).map((n) => n.host));
  return { questions, hosts: hosts.filter((h) => named.has(h)), rest: [...named].some((h) => !hosts.includes(h)), own: answers.some((a) => a.status === 'named') };
}

export type GeoView = ReturnType<typeof geoView>;
export type GeoReport = NonNullable<GeoView['report']>;
