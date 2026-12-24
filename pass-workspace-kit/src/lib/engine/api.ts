// The real engine (NEXT_PUBLIC_ENGINE=api): the live engine fed by the Pass API (backend/).
// A request is sent with POST /requests; GET /requests/{id} is then polled every second and every
// new backend event becomes what the screen shows: thinking lines, the plan, agent steps, Logs.
// Claude works in the site's GitHub Actions. Statuses drive the states: queued → a plan with its run on
// GitHub, working → Claude at work, building → its commit is being deployed, review → Draft ready with the preview
// and the files from GET /requests/{id}/changes. Approving sends POST /requests/{id}/approve and
// polls on until the merge is live in production.
// The backend keeps the sites and their history. Opening a request replays its stored events through
// the same code, so a past request looks as it did while it ran, in any browser.
// Static for now in this mode: questions from Pass, a second agent, the other checks, rollback.
import { forgetModel, lastModel, rememberModel, type ClaudeModel } from '../models';
import { me, useSession } from '../session';
import { siteLabel, versionsOf } from '../site';
import { derive } from '../view/derive';
import {
  client, ApiError, type ApiAgent, type ApiEvent, type ApiFileChange, type ApiRequest, type ApiSite, type ApiSummary, type SiteInput,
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
const SILENT = /^(New request · |Revision · |Claude started working$|Approved$)/;
/** The last event of a finished draft. What follows belongs to shipping it. */
const DRAFT_DONE = /^(Preview ready|No changes to preview)$/;
const REVISION = /^Revision · “([\s\S]*)”$/;
const RUN = /^Started a run in GitHub Actions · (\S+)$/;
/** Claude, or Pass before it, gave up or was stopped. */
const gaveUp = (e: ApiEvent) => e.level === 'error' || e.text === 'Stopped';

type Job = {
  /** Text sent to the backend. */
  text: string;
  /** A change to the draft under review, in the same request: no thinking block, the plan is marked as a revision. */
  revision: boolean;
  /** The Claude it was given to; null for a run from before it could be chosen. */
  model: ClaudeModel | null;
  id: string | null;
  seen: Set<string>;
  thoughts: string[];
  /** Card the plan created. */
  cardId: number | null;
  started: boolean;
  /** File the agent is expected to start from; replaced by the first file it edits. */
  file: string;
  edited: boolean;
  noChanges: boolean;
  /** Its run on GitHub. */
  href?: string;
  /** Settles once the backend has the request, with its id; null: it never got there. */
  sent: Promise<string | null> | null;
  errors: number;
  /** Approved: the poll now follows the merge and the production deployment. */
  shipping: boolean;
  /** Opened while it was already running: polls back off while nothing new arrives. */
  resumed: boolean;
  delay: number;
};

const newJob = (text: string, more: Partial<Job> = {}): Job => ({
  text, revision: false, model: null, id: null, seen: new Set(), thoughts: [], cardId: null, started: false, file: '', edited: false,
  noChanges: false, sent: null, errors: 0, shipping: false, resumed: false, delay: POLL_MS, ...more,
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
  logOpen: null, checks: idleChecks(), phase: null, offerAgent: false,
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

/** `replace` overwrites a file that the user has changed. */
export type AgentStep = 'enable' | 'replace' | 'confirm';
const AGENT_STEPS: Record<AgentStep, (siteId: string) => Promise<ApiAgent>> = {
  enable: client.enableAgent, replace: client.replaceAgentFile, confirm: client.confirmAgent,
};

export type ApiEngine = Engine & {
  /** Sites, then the last opened one with its history. */
  load(): Promise<void>;
  openSite(id: string): Promise<void>;
  openRequest(id: string): Promise<void>;
  /** Connect a repository, or change the address of a connected one. Throws with a reason to show. */
  connectSite(input: SiteInput): Promise<void>;
  removeSite(id: string): Promise<void>;
  /** Which Claude gets the next message on the open site. */
  pickModel(model: ClaudeModel): void;
  /** Look at Claude's setup on the open site, or take its next step. The answer is in the store. */
  askAgent(what?: AgentStep): Promise<void>;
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
  /** Answers about Claude's setup: a slow one must not replace a newer one. */
  let agentTurn = 0;
  let agentBusy = false;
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
    set({ phase: 'failed' });
    live.ingest({ type: 'failed', text, keepDraft: j.revision });
    if (j.revision) draft = j;
  };

  function plan(j: Job) {
    if (j.cardId != null) return;
    if (!j.revision) live.ingest({ type: 'think.done', lines: j.thoughts.length ? j.thoughts : undefined });
    j.cardId = get().next;
    live.ingest({
      type: 'plan',
      revision: j.revision,
      text: j.revision ? 'Updating the draft:' : 'One task, on a draft branch:',
      tasks: [{ title: j.text, file: j.file, agent: 'claude' }],
    });
  }

  /** The task of the plan is being worked on. */
  function begin(j: Job) {
    plan(j);
    if (j.started) return;
    j.started = true;
    live.ingest({ type: 'task.start', cardId: j.cardId as number });
  }

  function apply(j: Job, e: ApiEvent) {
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
      const run = e.text.match(RUN);
      if (run) { j.href = run[1]; plan(j); live.ingest({ type: 'plan.link', href: run[1] }); }
      // Requests from before Claude: another agent worked inside the backend.
      if (/^Starting agent/.test(e.text) || e.source.startsWith('agent-')) begin(j);
    }
    if (e.text === 'Claude started working') begin(j);

    if (j.cardId == null || !j.started) return;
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
    else {
      // A change that came to nothing also ends in review: with the draft from before it.
      const last = inOrder(r).reverse().find((e) => gaveUp(e) || DRAFT_DONE.test(e.text));
      if (last && gaveUp(last)) draftKept(j, r, last); else draftReady(j, r);
    }
    void refresh();
    if (!j.shipping && get().stopped) void askAgent().then(() => { if (get().stopped && get().phase === 'failed') offer(); });
    else if (j.revision) void askAgent();
  }

  function notDone(r: ApiRequest) {
    const href = r.run_url ?? undefined;
    if (r.status === 'stopped') { live.ingest({ type: 'stopped', href }); return; }
    const err = inOrder(r).reverse().find((e) => e.level === 'error');
    live.ingest({ type: 'failed', text: err ? err.text : 'the request was ' + r.status, href });
  }

  function draftKept(j: Job, r: ApiRequest, e: ApiEvent) {
    const href = r.run_url ?? undefined;
    live.ingest(e.level === 'error' ? { type: 'failed', text: e.text, href, keepDraft: true } : { type: 'stopped', href, keepDraft: true });
    draft = j;
  }

  function draftReady(j: Job, r: ApiRequest) {
    begin(j);
    draft = j;
    const cardId = j.cardId as number;
    // The new diff covers the whole draft, so the cards of its earlier versions are set aside.
    set((s) => {
      const reqId = s.request?.id;
      return { cards: s.cards.map((c) => (c.reqId === reqId && c.id !== cardId && c.status === 'review' ? { ...c, status: 'discarded' as const } : c)) };
    });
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
      model: j.model ?? undefined,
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
        apply(j, e);
      }
      if (r.stopping) { halted(j); return; } // Stop was pressed in another window
      follow(j, r);
      const news = j.seen.size > before || j.cardId !== card;
      if (FINISHED.has(r.status)) { finish(j, r); return; }
      if (news) j.delay = POLL_MS; else slower(j);
      poll(j);
    }, j.delay);
  }

  /** Show the backend's status. Events usually say as much, but the status has the last word. */
  function follow(j: Job, r: ApiRequest) {
    if (get().phase !== r.status) set({ phase: r.status });
    if (r.status === 'working' || r.status === 'building') begin(j);
  }

  function slower(j: Job) {
    if (j.resumed) j.delay = Math.min(j.delay * 2, MAX_POLL_MS);
  }

  /** Requests that are stopped on screen while the backend still winds them up. False: not as the screen says. */
  const windingUp = new Map<string, Promise<boolean>>();
  const woundUp = (id: string | null) => (id && windingUp.get(id)) || Promise.resolve(true);

  /** Show the work as stopped right away. GitHub takes up to a minute to end the run; nobody has to watch that. */
  function halted(j: Job) {
    drop();
    set({ phase: j.revision ? 'review' : 'stopped' });
    live.ingest({ type: 'log', src: 'pass', text: 'Stopped by ' + me().short, lvl: 'warn' });
    live.ingest({ type: 'stopped', href: j.href, keepDraft: j.revision });
    if (j.revision) draft = j;
    const done = windUp(j);
    const track = (id: string | null) => {
      if (!id) return;
      windingUp.set(id, done);
      void done.finally(() => { if (windingUp.get(id) === done) windingUp.delete(id); });
    };
    if (j.id) track(j.id); else void j.sent?.then(track);
  }

  /** Pass Stop on and wait until the backend is done with the request. */
  async function windUp(j: Job): Promise<boolean> {
    const id = await (j.sent ?? j.id);
    if (!id) return true; // it was not sent, so nothing runs
    let r: ApiRequest | null = null;
    let failure = '';
    for (let errors = 0; errors < MAX_POLL_ERRORS && (!r || r.stopping);) {
      try {
        // Until the backend has heard it, repeat Stop itself.
        r = r ? await client.getRequest(id) : await client.stopRequest(id);
        errors = 0;
      } catch (err) {
        errors++;
        failure = message(err);
      }
      if (!r || r.stopping) await new Promise((next) => setTimeout(next, POLL_MS));
    }
    void refresh();
    const last = r && inOrder(r).reverse().find((e) => gaveUp(e) || DRAFT_DONE.test(e.text));
    const asShown = !!last && last.text === 'Stopped';
    // It had ended by itself just before, or Stop did not get through: show what is really there.
    if (!asShown && !job && get().openId === id) {
      await show(id);
      if (!r) live.ingest({ type: 'note', text: 'Couldn’t stop Claude: ' + sentence(failure) + ' Press ■ again, or cancel the run on GitHub.' });
    }
    return asShown;
  }

  /** Show a stored request: its events run through the same code as live ones, at their own times. */
  function replay(r: ApiRequest) {
    const { requests, tab } = get();
    // Counted from the end: a request from before Claude has no run of its own, only its later changes do.
    let changesLeft = r.events.filter((e) => REVISION.test(e.text)).length;
    const modelNow = () => r.runs[r.runs.length - 1 - changesLeft]?.model ?? null;
    let j = newJob(r.text, { id: r.id, model: modelNow(), resumed: true });
    let phase: 'work' | 'ready' | 'shipping' | 'live' = 'work';
    let merged = false;
    let kept = false; // a draft is there, and the work is a change to it
    set({ phase: r.status });
    try {
      clock = Date.parse(r.created_at);
      set({ reqId: Math.max(0, requests.length - 1 - requests.findIndex((x) => x.id === r.id)) });
      live.submit(r.text);
      for (const e of inOrder(r)) {
        clock = Date.parse(e.ts);
        j.seen.add(e.id);
        const revision = phase === 'ready' && e.text.match(REVISION);
        if (revision) {
          live.submit(revision[1]);
          changesLeft--;
          j = newJob(revision[1], { revision: true, id: r.id, model: modelNow(), seen: j.seen, resumed: true });
          phase = 'work';
          kept = true;
          continue;
        }
        if (phase === 'ready' && e.level !== 'error') { phase = 'shipping'; live.ingest({ type: 'ship.start' }); }
        apply(j, e);
        if (phase === 'work') {
          if (DRAFT_DONE.test(e.text)) { phase = 'ready'; draftReady(j, r); }
          else if (kept && gaveUp(e)) { phase = 'ready'; draftKept(j, r, e); }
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
        else if (r.stopping) halted(j);
        else if (!FINISHED.has(r.status)) {
          follow(j, r);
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
    await show(id);
  }

  async function show(id: string) {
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

  /** Claude is not set up for the open site, so far as anybody has looked. */
  const notReady = () => { const { agent } = get(); return !!agent && agent.state !== 'ready'; };
  const offer = () => { if (notReady()) set({ offerAgent: true }); };

  async function askAgent(what?: AgentStep) {
    const { siteId } = get();
    if (!siteId || (agentBusy && !what)) return; // the answer to a click is on its way
    const n = ++agentTurn;
    if (what) agentBusy = true;
    const ask = what ? AGENT_STEPS[what] : client.getAgent;
    try {
      const agent = await ask(siteId);
      if (n === agentTurn) set({ agent, agentError: '', ...(agent.state === 'ready' ? { offerAgent: false } : {}) });
    } catch (err) {
      if (n === agentTurn) set({ agentError: message(err) });
    } finally {
      if (what) agentBusy = false;
    }
  }

  const labels = (site: ApiSite) => {
    const { name, host } = siteLabel(site);
    return { siteName: name, siteHost: host, prodUrl: site.production_url };
  };

  async function showSite(site: ApiSite) {
    rememberSite(site.id);
    const current = turnTo({ ...facts([]), ...labels(site), siteId: site.id, model: lastModel(site.id), navQ: '', load: 'loading', agent: null, agentError: '' });
    agentBusy = false;
    void askAgent();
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
      else set({ ...facts([]), siteId: null, siteName: '', siteHost: '', prodUrl: null, agent: null, agentError: '', load: 'ready' });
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
    forgetModel(id);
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
    const asShown = await woundUp(j.id);
    if (job !== j) return;
    if (!asShown) { await show(j.id as string); return; } // the draft is not the one on screen
    try {
      await client.approveRequest(j.id as string);
      if (job === j) poll(j);
    } catch (err) {
      if (job !== j) return;
      drop();
      live.ingest({ type: 'ship.failed', text: 'Couldn’t approve the draft: ' + sentence(message(err)) });
    }
  }

  /** Send a request, or a change to the draft under review. `before` is the screen without it. */
  async function start(text: string, before: WorkspaceState) {
    drop();
    const kept = before.ready ? draft : null;
    draft = null;
    const siteId = get().siteId as string;
    const { model } = before;
    const j = newJob(text, kept ? { revision: true, id: kept.id, model } : { model });
    job = j;
    set({ phase: 'queued', offerAgent: false, ...(kept ? {} : { openId: null }) });
    const shown = get().request;
    const send = async () => {
      if (!kept) return client.createRequest(siteId, text, model);
      // A run that was just stopped may still hold the draft's branch.
      const asShown = await woundUp(kept.id);
      if (job !== j) return null; // stopped before it was sent
      if (!asShown) { await show(kept.id as string); set({ draft: text }); return null; }
      return client.reviseRequest(kept.id as string, text, model);
    };
    try {
      const sending = send();
      j.sent = sending.then((r) => r && r.id, () => null);
      const r = await sending;
      if (!r) return;
      if (!kept && get().request === shown) set({ openId: r.id });
      if (get().siteId === siteId && !kept) set((s) => ({ requests: [{ ...r, updated_at: r.created_at }, ...s.requests.filter((x) => x.id !== r.id)] }));
      if (job !== j) return;
      if (kept) {
        const events = inOrder(r);
        const from = events.findLastIndex((e) => REVISION.test(e.text));
        j.seen = new Set(events.slice(0, from + 1).map((e) => e.id));
      }
      j.id = r.id;
      poll(j);
    } catch (err) {
      if (job !== j) return;
      if (kept) draft = kept;
      if (err instanceof ApiError && err.code === 'agent_not_ready') {
        // Nothing was started. Take the message back into the field and offer to set Claude up.
        drop();
        const { messages, cards, history, request, ready, stopped, mode, previewUrl, checks, phase, openId, reqId } = before;
        set({ messages, cards, history, request, ready, stopped, mode, previewUrl, checks, phase, openId, reqId, splitting: false, draft: text });
        await askAgent();
        offer();
        return;
      }
      fail(j, message(err));
      if (kept) draft = kept;
    }
  }

  function submit(raw: string) {
    const before = get();
    const text = raw.trim();
    if (!text || !before.siteId || before.load !== 'ready') return;
    if (derive(before).busy) return;
    if (notReady()) { set({ draft: text, offerAgent: true }); return; }
    live.submit(text);
    if (get().messages !== before.messages) void start(text, before);
  }

  return {
    ...live,
    submit,
    revise: (text) => submit(text),
    answer: (opt) => (typeof opt === 'string' ? submit(opt) : live.answer(opt)),
    // Once approved there is nothing to stop: the draft may already be merged.
    stop: () => { if (job && !get().shipping) halted(job); },
    approve: () => { void approve(); },
    newSession: () => {
      if (get().load !== 'ready') return;
      live.newSession();
      if (!get().request) { drop(); draft = null; set({ openId: null, phase: null, offerAgent: false }); }
    },
    dispose: () => { turn++; drop(); draft = null; live.dispose(); },
    load,
    openSite,
    openRequest,
    connectSite,
    removeSite,
    pickModel: (model) => {
      const { siteId } = get();
      if (!siteId) return;
      rememberModel(siteId, model);
      set({ model });
    },
    askAgent,
    tick: () => {
      const { requests, openId } = get();
      if (requests.some((r) => r.id !== openId && !FINISHED.has(r.status))) void refresh();
    },
  };
}
