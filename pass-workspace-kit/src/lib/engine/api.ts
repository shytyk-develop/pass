// The real engine (NEXT_PUBLIC_ENGINE=api): the live engine fed by the Pass API (backend/).
// A request is sent with POST /requests; GET /requests/{id} is then polled every second and every
// new backend event becomes what the screen shows: thinking lines, the plan, agent steps, Logs.
// Statuses drive the states: working → a plan with agent-1, review → Draft ready with the preview
// and the files from GET /requests/{id}/changes. Approving sends POST /requests/{id}/approve and
// polls on until the merge is live in production.
// The backend keeps the sites and their history. Opening a request replays its stored events through
// the same code, so a past request looks as it did while it ran, in any browser.
// Static for now in this mode: questions from Pass, a second agent, the checks, rollback.
import { me, useSession } from '../session';
import { siteLabel, versionsOf } from '../site';
import {
  client, ApiError, type ApiEvent, type ApiFileChange, type ApiRequest, type ApiSite, type ApiSummary, type SiteInput,
} from './client';
import { idleChecks } from './data';
import { createLiveEngine, type StoreApi } from './live';
import type { Deployment, DiffHunk, DiffSign, Engine, LogLevel, Step, StepType, WorkspaceState } from './types';

const POLL_MS = 1000;
/** For a request picked up on the way, polls that bring nothing new are spaced out up to this. */
const MAX_POLL_MS = 10_000;
/** Consecutive failed polls before the request is reported as lost. */
const MAX_POLL_ERRORS = 5;
const FINISHED = new Set(['review', 'live', 'failed', 'stopped']);
/** Lines of one file's diff shown in the Changes tab. */
const MAX_DIFF_LINES = 400;

/** Backend events the chat already says in its own words. */
const SILENT = /^(New request · |Approved$)/;
/** The last event of a finished draft. What follows belongs to shipping it. */
const DRAFT_DONE = /^(Preview ready|No changes to preview)$/;

type Job = {
  /** Text sent to the backend. */
  text: string;
  /** A revision of a draft under review: no thinking block, the plan is marked as a revision. */
  revision: boolean;
  id: string | null;
  seen: Set<string>;
  thoughts: string[];
  /** Card the plan created for agent-1. */
  cardId: number | null;
  /** File the agent is expected to start from; replaced by the first file it edits. */
  file: string;
  edited: boolean;
  noChanges: boolean;
  errors: number;
  /** Approved: the poll now follows the merge and the production deployment. */
  shipping: boolean;
  /** Opened while it was already running: polls back off while nothing new arrives. */
  resumed: boolean;
  delay: number;
};

const newJob = (text: string, more: Partial<Job> = {}): Job => ({
  text, revision: false, id: null, seen: new Set(), thoughts: [], cardId: null, file: 'app/page.tsx', edited: false,
  noChanges: false, errors: 0, shipping: false, resumed: false, delay: POLL_MS, ...more,
});

const message = (err: unknown) => (err instanceof Error ? err.message : String(err));
const inOrder = (r: ApiRequest) => [...r.events].sort((a, b) => a.ts.localeCompare(b.ts));
const sentence = (text: string) => text.replace(/\.?$/, '.');

/** Why an approved draft is not live, for the chat. */
const shipFailed = (why: string, merged: boolean) => (merged
  ? 'The draft is merged, but the live site is not updated yet: ' + sentence(why) + ' Approve again to re-check the deploy.'
  : 'Couldn’t ship the draft: ' + sentence(why) + ' Nothing changed on the live site.');

/** An empty conversation. Message and card ids go on counting, so late answers cannot hit new ones. */
const blank = (): Partial<WorkspaceState> => ({
  messages: [], cards: [], logs: [], history: [], request: null, openId: null, draft: '', asking: false, splitting: false,
  shipping: false, ready: false, awaiting: null, stopped: false, mode: 'live', previewUrl: null, toast: null, open: {},
  logOpen: null, checks: idleChecks(),
});

/** What the site's history says about its live versions. */
function facts(requests: ApiSummary[]): Partial<WorkspaceState> {
  const versions = versionsOf(requests);
  const deployments: Deployment[] = requests.filter((r) => r.status === 'live')
    .map((r) => ({ v: versions.get(r.id) as number, title: r.text, who: me().short, at: Date.parse(r.updated_at) }))
    .sort((a, b) => b.v - a.v);
  return { requests, deployments, version: deployments.length, reqId: requests.length };
}

/** The site opened last in this browser, separately for each person. */
const siteKey = () => { const s = useSession.getState(); return 'pass-site' + (s.status === 'in' ? ':' + s.user.id : ''); };
const lastSite = () => { try { return localStorage.getItem(siteKey()); } catch { return null; } };
const rememberSite = (id: string) => { try { localStorage.setItem(siteKey(), id); } catch { /* not remembered */ } };

export type ApiEngine = Engine & {
  /** Sites, then the last opened one with its history. */
  load(): Promise<void>;
  openSite(id: string): Promise<void>;
  openRequest(id: string): Promise<void>;
  /** Connect a repository, or change the address of a connected one. Throws with a reason to show. */
  connectSite(input: SiteInput): Promise<void>;
  removeSite(id: string): Promise<void>;
  /** Now and then: catch up with requests that run in the background. */
  tick(): void;
};

const level = (l: string): LogLevel => (l === 'error' || l === 'warn' ? l : 'info');

/** Log source for a backend event, matching the filters in the Logs tab. */
function source(e: ApiEvent): string {
  if (e.source !== 'pass') return e.source;
  if (/^(Committing|Committed) /.test(e.text)) return 'build';
  if (/^(Preview|Production|Opened PR|Merged PR|Waiting for the production) ?/.test(e.text)) return 'deploy';
  return 'pass';
}

/** What Pass does before handing work to an agent, as a thinking line. */
function thought(text: string): string | null {
  let m = text.match(/^Creating branch (\S+) from (\S+)/);
  if (m) return 'Work on a draft branch, ' + m[1] + ', so ' + m[2] + ' and the live site stay untouched.';
  m = text.match(/^Loaded repo tree · (\d+) files · focus (\S+)/);
  if (m) return 'The repository has ' + m[1] + ' files; start from ' + m[2] + '.';
  return null;
}

/** An agent event as a step in its task row. */
function step(text: string): Step | null {
  const m = text.match(/^(Read|Edit|Finish) · ?(.*)$|^(Read|Edit) (.+)$/);
  if (!m) return { type: 'run', text };
  const verb = m[1] || m[3];
  const rest = m[2] ?? m[4];
  const type: StepType = verb === 'Read' ? 'read' : verb === 'Edit' ? 'edit' : 'check';
  return { type, text: verb === 'Finish' ? rest || 'Done' : verb + ' ' + rest };
}

/** A GitHub compare entry as a hunk for the Changes tab. */
function hunk(f: ApiFileChange): DiffHunk {
  const stats = ['+' + f.additions, f.deletions ? '−' + f.deletions : ''].filter(Boolean).join(' ');
  const lines: [DiffSign, string][] = [];
  for (const raw of (f.patch || '').split('\n')) {
    if (lines.length >= MAX_DIFF_LINES) { lines.push([' ', '…']); break; }
    if (raw.startsWith('\\')) continue; // "\ No newline at end of file"
    const sign = raw[0];
    if (sign === '+' || sign === '-') lines.push([sign, raw.slice(1)]);
    else if (raw.startsWith('@@')) lines.push([' ', raw.replace(/^@@[^@]*@@ ?/, '⋯ ')]);
    else lines.push([' ', raw.slice(1)]);
  }
  if (!f.patch) lines.push([' ', '(binary or too large to show)']);
  return { file: f.filename, stats, lines };
}

export function createApiEngine(store: StoreApi): ApiEngine {
  const { get, set } = store;
  /** The moment being replayed; null when things happen now. */
  let clock: number | null = null;
  const live = createLiveEngine(store, () => clock ?? Date.now());
  /** Goes up when the screen turns to something else: answers to earlier loads are then dropped. */
  let turn = 0;
  let refreshes = 0;
  let job: Job | null = null;
  /** The finished job whose draft is under review: what Approve ships. */
  let draft: Job | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  /** Forget the running job. Polls still in flight see a different job and drop their result. */
  const drop = () => {
    job = null;
    if (timer) { clearTimeout(timer); timer = null; }
  };

  const fail = (j: Job, text: string) => {
    if (job !== j) return;
    drop();
    if (j.shipping) {
      // The backend carries on without us, and approving twice is safe.
      live.ingest({ type: 'ship.failed', text: sentence(text) + ' The deploy may still be running. Approve again to check on it.' });
      return;
    }
    live.ingest({ type: 'failed', text });
  };

  function plan(j: Job, r: ApiRequest) {
    if (j.cardId != null) return;
    if (!j.revision) live.ingest({ type: 'think.done', lines: j.thoughts.length ? j.thoughts : undefined });
    j.cardId = get().next;
    live.ingest({
      type: 'plan',
      revision: j.revision,
      text: j.revision ? 'Updating the draft:' : 'One task, on a draft branch:',
      tasks: [{ title: r.text, file: j.file, agent: 'agent-1' }],
    });
    live.ingest({ type: 'task.start', cardId: j.cardId });
  }

  function apply(j: Job, r: ApiRequest, e: ApiEvent) {
    if (!SILENT.test(e.text)) live.ingest({ type: 'log', src: source(e), text: e.text, lvl: level(e.level) });

    const focus = e.text.match(/· focus (\S+)/);
    if (focus) j.file = focus[1];
    if (e.text === 'No changes to preview') j.noChanges = true;

    if (j.cardId == null) {
      const line = thought(e.text);
      if (line && !j.revision) {
        j.thoughts.push(line);
        live.ingest({ type: 'think.progress', lines: j.thoughts.slice() });
      }
      if (/^Starting agent/.test(e.text) || e.source.startsWith('agent-')) plan(j, r);
    }

    if (j.cardId == null) return;
    const cardId = j.cardId;
    if (e.source.startsWith('agent-')) {
      const st = step(e.text);
      if (!st) return;
      if (st.type === 'edit' && !j.edited) {
        // The task row names the file the agent actually changed.
        j.edited = true;
        const file = st.text.replace(/^Edit /, '');
        set((s) => ({ cards: s.cards.map((c) => (c.id === cardId ? { ...c, file } : c)) }));
      }
      live.ingest({ type: 'task.step', cardId, step: st });
    } else if (/^Committed /.test(e.text)) {
      live.ingest({ type: 'task.step', cardId, step: { type: 'run', text: e.text.replace(/^Committed/, 'Commit') } });
    } else if (e.text === 'Preview ready') {
      live.ingest({ type: 'task.step', cardId, step: { type: 'check', text: 'Preview deployed' } });
    }
  }

  function shipped(r: ApiRequest) {
    if (r.status === 'live') {
      draft = null;
      live.ingest({ type: 'deployed', v: get().version + 1 });
      return;
    }
    const err = inOrder(r).reverse().find((e) => e.level === 'error');
    live.ingest({ type: 'ship.failed', text: shipFailed(err ? err.text : 'the request is ' + r.status, r.status === 'failed') });
  }

  function finish(j: Job, r: ApiRequest) {
    drop();
    if (j.shipping) shipped(r);
    else if (r.status === 'failed' || r.status === 'stopped') notDone(r);
    else draftReady(j, r);
    void refresh();
  }

  function notDone(r: ApiRequest) {
    const err = inOrder(r).reverse().find((e) => e.level === 'error');
    live.ingest({ type: 'failed', text: err ? err.text : 'the request was ' + r.status });
  }

  function draftReady(j: Job, r: ApiRequest) {
    plan(j, r);
    draft = j;
    const cardId = j.cardId as number;
    live.ingest({ type: 'task.done', cardId });
    void changes(r.id, cardId);
    // Only the preview build really ran; the other checks stay idle instead of claiming a pass.
    live.ingest({
      type: 'checks',
      items: get().checks.map((c) => (
        c.name === 'Build'
          ? { ...c, status: r.preview_url ? 'pass' as const : 'idle' as const, detail: r.preview_url ? 'preview ok' : '—' }
          : { ...c, status: 'idle' as const, detail: '—' }
      )),
    });
    live.ingest({
      type: 'draft.ready',
      previewUrl: r.preview_url,
      warns: j.noChanges ? ['The agent made no changes'] : [],
      checkLabel: r.preview_url ? 'Preview deployed' : undefined,
      checkDetail: r.preview_url ? r.branch || '' : undefined,
    });
  }

  /** Files the draft changed, for the Changes tab and the draft card. */
  async function changes(requestId: string, cardId: number) {
    let files: ApiFileChange[];
    try {
      files = await client.getChanges(requestId);
    } catch (err) {
      if (!get().cards.some((c) => c.id === cardId)) return; // another request is on screen
      live.ingest({ type: 'log', src: 'pass', text: 'Could not load changes · ' + (err instanceof Error ? err.message : String(err)), lvl: 'warn' });
      return;
    }
    if (!files.length || !get().cards.some((c) => c.id === cardId)) return;
    const diffHunks = files.map(hunk);
    const adds = files.reduce((n, f) => n + f.additions, 0);
    const dels = files.reduce((n, f) => n + f.deletions, 0);
    set((s) => ({
      cards: s.cards.map((c) => (c.id === cardId ? {
        ...c,
        file: files.length > 1 ? files.length + ' files' : files[0].filename,
        diffHunk: { file: diffHunks[0].file, stats: ['+' + adds, dels ? '−' + dels : ''].filter(Boolean).join(' '), lines: diffHunks[0].lines },
        diffHunks,
      } : c)),
    }));
  }

  function poll(j: Job) {
    timer = setTimeout(async () => {
      if (job !== j || !j.id) return;
      let r: ApiRequest;
      try {
        r = await client.getRequest(j.id);
        j.errors = 0;
      } catch (err) {
        if (job !== j) return;
        if (++j.errors >= MAX_POLL_ERRORS) {
          fail(j, err instanceof ApiError ? err.message : 'Lost connection to the Pass API.');
        } else { slower(j); poll(j); }
        return;
      }
      if (job !== j) return;
      const before = j.seen.size, card = j.cardId;
      for (const e of inOrder(r)) {
        if (j.seen.has(e.id)) continue;
        j.seen.add(e.id);
        apply(j, r, e);
      }
      if (j.cardId == null && r.status !== 'thinking' && !FINISHED.has(r.status)) plan(j, r);
      const news = j.seen.size > before || j.cardId !== card;
      if (FINISHED.has(r.status)) { finish(j, r); return; }
      if (news) j.delay = POLL_MS; else slower(j);
      poll(j);
    }, j.delay);
  }

  function slower(j: Job) {
    if (j.resumed) j.delay = Math.min(j.delay * 2, MAX_POLL_MS);
  }

  /** Show a stored request: its events run through the same code as live ones, at their own times. */
  function replay(r: ApiRequest) {
    const { requests, tab } = get();
    const j = newJob(r.text, { id: r.id, resumed: true });
    let phase: 'work' | 'ready' | 'shipping' | 'live' = 'work';
    let merged = false;
    try {
      clock = Date.parse(r.created_at);
      set({ reqId: Math.max(0, requests.length - 1 - requests.findIndex((x) => x.id === r.id)) });
      live.submit(r.text);
      for (const e of inOrder(r)) {
        clock = Date.parse(e.ts);
        j.seen.add(e.id);
        if (phase === 'ready' && e.level !== 'error') { phase = 'shipping'; live.ingest({ type: 'ship.start' }); }
        apply(j, r, e);
        if (phase === 'work') {
          if (DRAFT_DONE.test(e.text)) { phase = 'ready'; draftReady(j, r); }
        } else if (e.level === 'error') {
          phase = 'ready';
          live.ingest({ type: 'ship.failed', text: shipFailed(e.text, merged) });
        } else if (e.text.startsWith('Merged PR')) merged = true;
        else if (e.text.startsWith('Production is live')) {
          phase = 'live';
          live.ingest({ type: 'deployed', v: versionsOf(requests).get(r.id) ?? get().version + 1 });
        }
      }
      if (phase === 'work') {
        if (r.status === 'failed' || r.status === 'stopped') notDone(r);
        else if (!FINISHED.has(r.status)) {
          if (j.cardId == null && r.status !== 'thinking') plan(j, r);
          job = j;
          poll(j);
        } else draftReady(j, r);
      } else if (r.status === 'deploying') {
        if (phase !== 'shipping') live.ingest({ type: 'ship.start' });
        j.shipping = true;
        job = j;
        poll(j);
      } else if (phase === 'shipping') set({ shipping: false });
      else if (phase === 'live') draft = null;
    } finally {
      clock = null;
    }
    // Replaying a deploy counted it once more; the history knows better.
    set({ ...facts(requests), openId: r.id, toast: null, tab, now: Date.now() });
  }

  /** Empty the screen for something else. The returned check says whether it is still what the screen shows. */
  function turnTo(next: Partial<WorkspaceState>) {
    drop();
    draft = null;
    const t = ++turn;
    set({ ...blank(), ...next });
    return () => t === turn;
  }

  async function openRequest(id: string) {
    if (id === get().openId && !get().stopped && get().load === 'ready') return;
    const current = turnTo({ openId: id, load: 'loading' });
    try {
      const r = await client.getRequest(id);
      if (!current()) return;
      replay(r);
      set({ load: 'ready' });
    } catch (err) {
      if (current()) set({ load: { error: message(err) } });
    }
  }

  const labels = (site: ApiSite) => {
    const { name, host } = siteLabel(site);
    return { siteName: name, siteHost: host, prodUrl: site.production_url };
  };

  async function showSite(site: ApiSite) {
    rememberSite(site.id);
    const current = turnTo({ ...facts([]), ...labels(site), siteId: site.id, navQ: '', load: 'loading' });
    try {
      const requests = await client.listRequests(site.id);
      if (!current()) return;
      set(facts(requests));
      if (requests.length) await openRequest(requests[0].id);
      else set({ load: 'ready' });
    } catch (err) {
      if (current()) set({ load: { error: message(err) } });
    }
  }

  async function openSite(id: string) {
    const site = get().sites.find((x) => x.id === id);
    if (site && id !== get().siteId) await showSite(site);
  }

  async function load() {
    const current = turnTo({ load: 'loading' });
    try {
      const sites = await client.getSites();
      if (!current()) return;
      set({ sites });
      const last = lastSite();
      const site = sites.find((x) => x.id === last) ?? sites[0];
      if (site) await showSite(site);
      else set({ ...facts([]), siteId: null, siteName: '', siteHost: '', prodUrl: null, load: 'ready' });
    } catch (err) {
      if (current()) set({ load: { error: message(err) } });
    }
  }

  async function connectSite(input: SiteInput) {
    const site = await client.connectSite(input);
    const known = get().sites.some((x) => x.id === site.id);
    set((s) => ({ sites: known ? s.sites.map((x) => (x.id === site.id ? site : x)) : s.sites.concat(site) }));
    if (site.id === get().siteId) set(labels(site));
    else await showSite(site);
  }

  async function removeSite(id: string) {
    await client.deleteSite(id);
    set((s) => ({ sites: s.sites.filter((x) => x.id !== id) }));
    if (id === get().siteId) await load();
  }

  /** Bring the history up to date. A failure is left for the next time. */
  async function refresh() {
    const { siteId } = get();
    if (!siteId) return;
    const n = ++refreshes;
    try {
      const requests = await client.listRequests(siteId);
      if (n === refreshes && siteId === get().siteId) set(facts(requests));
    } catch { /* next time */ }
  }

  async function approve() {
    const s = get();
    if (!draft || !s.ready || s.shipping) return;
    const j: Job = { ...draft, seen: new Set(draft.seen), errors: 0, shipping: true, resumed: false, delay: POLL_MS };
    drop();
    job = j;
    live.ingest({ type: 'ship.start' });
    try {
      await client.approveRequest(j.id as string);
      if (job === j) poll(j);
    } catch (err) {
      if (job !== j) return;
      drop();
      live.ingest({ type: 'ship.failed', text: 'Couldn’t approve the draft: ' + sentence(message(err)) });
    }
  }

  async function start(text: string, revision: boolean) {
    drop();
    draft = null;
    const siteId = get().siteId as string;
    const j = newJob(text, { revision });
    job = j;
    set({ openId: null });
    try {
      const r = await client.createRequest(siteId, text);
      if (get().siteId === siteId) set((s) => ({ requests: [{ ...r, updated_at: r.created_at }, ...s.requests.filter((x) => x.id !== r.id)] }));
      if (job !== j) return;
      j.id = r.id;
      set({ openId: r.id });
      poll(j);
    } catch (err) {
      fail(j, message(err));
    }
  }

  function submit(text: string) {
    const before = get();
    if (!before.siteId || before.load !== 'ready') return;
    live.submit(text);
    const after = get();
    if (after.request && after.request !== before.request) {
      void start(after.request.text, false);
    } else if (before.ready && !after.ready && after.splitting && after.request) {
      // A change to a draft under review. Each backend request starts from the live code, so it gets the
      // original ask plus the change; the old draft's cards are set aside.
      const reqId = after.request.id;
      set((s) => ({ cards: s.cards.map((c) => (c.reqId === reqId && c.status === 'review' ? { ...c, status: 'discarded' as const } : c)) }));
      void start(after.request.text + '\n\nThen: ' + text.trim(), true);
    }
  }

  return {
    ...live,
    submit,
    revise: (text) => submit(text),
    answer: (opt) => (typeof opt === 'string' ? submit(opt) : live.answer(opt)),
    // The API has no cancel yet: the screen stops following the request; the backend job runs out on its own.
    // Once approved there is nothing to stop: the draft may already be merged.
    stop: () => {
      if (get().shipping) return;
      drop();
      live.stop();
    },
    approve: () => { void approve(); },
    newSession: () => {
      if (get().load !== 'ready') return;
      live.newSession();
      if (!get().request) { drop(); draft = null; set({ openId: null }); }
    },
    dispose: () => { turn++; drop(); draft = null; live.dispose(); },
    load,
    openSite,
    openRequest,
    connectSite,
    removeSite,
    tick: () => {
      const { requests, openId } = get();
      if (requests.some((r) => r.id !== openId && !FINISHED.has(r.status))) void refresh();
    },
  };
}
