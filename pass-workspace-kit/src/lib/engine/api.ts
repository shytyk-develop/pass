// The real engine (NEXT_PUBLIC_ENGINE=api): the live engine fed by the Pass API (backend/).
// A request is sent with POST /requests; GET /requests/{id} is then polled every second and every
// new backend event becomes what the screen shows: thinking lines, the plan, agent steps, Logs.
// The agent works in the site's GitHub Actions. Statuses drive the states: queued → a plan with its run on
// GitHub, working → the agent at work, building → its commit is being deployed, review → Draft ready with the preview
// and the files from GET /requests/{id}/changes. Approving sends POST /requests/{id}/approve and
// polls on until the merge is live in production.
// The backend keeps the sites and their history. Opening a request replays its stored events through
// the same code, so a past request looks as it did while it ran, in any browser.
// Going to another site and back finds the first one as it was left (`left`), and what the backend has since then is
// filled in afterwards. All of that lives in this page only: after a reload every site opens with a new request.
// Going back to a version is a request too, without an agent: it is only published (POST /sites/{id}/restore).
// Static for now in this mode: questions from Pass, a second agent, the other checks.
import { auditing, auditor, isFresh } from '../audit';
import { agentName, choiceOf, CLAUDE, forgetChoice, fullName, hasChosen, lastChoice, missing, providerOf, rememberChoice, siteKey as keyOf, type Choice } from '../models';
import { learnPace, paceOf } from '../pace';
import { me, useSession } from '../session';
import { siteLabel, targetNamed, versionsOf } from '../site';
import { derive } from '../view/derive';
import {
  client, ApiError, type ApiAgent, type ApiCellText, type ApiEvent, type ApiFileChange, type ApiGeo, type ApiRequest, type ApiRestorePlan, type ApiRun, type ApiSite, type ApiSummary, type Customers, type SiteInput,
} from './client';
import { idleChecks } from './data';
import { createLiveEngine, type StoreApi } from './live';
import type { Action, Deployment, DiffHunk, DiffSign, Engine, LogLevel, Stage, Step, StepType, WorkspaceState } from './types';

const POLL_MS = 1000;
/** For a request picked up on the way, polls that bring nothing new are spaced out up to this. */
const MAX_POLL_MS = 10_000;
/** How often to ask while the live site is being read. */
const GEO_POLL_MS = 2_000;
/** An audit takes many minutes, and the backend itself asks GitHub no more often than this. */
const AUDIT_POLL_MS = 5_000;
/** Olostep may take half an hour, and Pass looks there only now and then. */
const ANSWERS_POLL_MS = 30_000;
/** When to ask about the GEO window again. null: nothing goes on. */
function geoPause(geo: ApiGeo | null): number | null {
  if (geo?.running) return GEO_POLL_MS;
  if (auditing(geo)) return AUDIT_POLL_MS;
  if (geo?.answers?.status !== 'running') return null;
  const { next_look, stopping } = geo.answers;
  return !next_look || stopping ? AUDIT_POLL_MS : Math.min(ANSWERS_POLL_MS, Math.max(AUDIT_POLL_MS, Date.parse(next_look) - Date.now()));
}
/** Consecutive failed polls before the request is reported as lost. */
const MAX_POLL_ERRORS = 5;
const FINISHED = new Set(['review', 'live', 'failed', 'stopped', 'unchanged']);
/** Lines of one file's diff shown in the Changes window. */
const MAX_DIFF_LINES = 2000;

/** Backend events the chat already says in its own words. */
const SILENT = /^(New request · |Revision · |\S+ started working$|Repository checked out$|\S+ finished working$|Approved$)/;
/** The last event of a finished draft. What follows belongs to shipping it. */
const DRAFT_DONE = /^(Preview ready|No changes to preview)$/;
const REVISION = /^Revision · “([\s\S]*)”$/;
const RUN = /^Started a run in GitHub Actions · (\S+)$/;
/** “Codex started working”: every agent says it in the same words. */
const STARTED = /^\S+ started working$/;
const FINISHED_WORK = /^\S+ finished working$/;
/** The agent, or Pass before it, gave up or was stopped. */
const gaveUp = (e: ApiEvent) => e.level === 'error' || e.text === 'Stopped' || e.text === UNCHANGED;
/** The agent is done and found nothing to change. */
const UNCHANGED = 'Nothing changed';
/** Why a draft or a version did not go live, when that needs another way on. */
const CONFLICT = /^The draft conflicts with the site/;
const MOVED = /^The site has changed since you confirmed/;
const MISMATCH = /Different files: |too many files to list/;
/** What the draft is asked when the site has changed in the same place. */
const UPDATE = 'Update the draft to the site as it is now';

type Job = {
  /** Text sent to the backend. */
  text: string;
  /** A change to the draft under review, in the same request: no thinking block, the plan is marked as a revision. */
  revision: boolean;
  /** Who it was given to; null for a request from before Claude. */
  run: ApiRun | null;
  /** GEO findings that it is to fix. */
  findings: string[];
  id: string | null;
  seen: Set<string>;
  thoughts: string[];
  /** Card the plan created. */
  cardId: number | null;
  started: boolean;
  /** File the agent is expected to start from; replaced by the first file it edits. */
  file: string;
  edited: boolean;
  /** When the agent got to work, by this browser's clock, and whether it is done. */
  workFrom: number | null;
  worked: boolean;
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
  text, revision: false, run: null, findings: [], id: null, seen: new Set(), thoughts: [], cardId: null, started: false, file: '', edited: false,
  workFrom: null, worked: false, noChanges: false, sent: null, errors: 0, shipping: false, resumed: false, delay: POLL_MS, ...more,
});

const message = (err: unknown) => (err instanceof Error ? err.message : String(err));
/** How many opened requests, and how many diffs, are remembered. */
const MAX_SEEN = 40;
/** Sites whose history is read before anybody asks for it. */
const MAX_AHEAD = 12;

const inOrder = (r: ApiRequest) => [...r.events].sort((a, b) => a.ts.localeCompare(b.ts));
const sentence = (text: string) => text.replace(/\.?$/, '.');

/** Why an approved draft is not live, for the chat. */
const shipFailed = (why: string, merged: boolean) => (merged
  ? 'The draft is merged, but the live site is not updated yet: ' + sentence(why) + ' Approve again to re-check the deploy.'
  : 'Couldn’t ship the draft: ' + sentence(why) + ' Nothing changed on the live site.');

const shipFailure = (why: string, merged: boolean) => ({
  type: 'ship.failed' as const, text: shipFailed(why, merged), actions: merged ? ['versions' as const] : CONFLICT.test(why) ? ['update' as const] : undefined,
});

/** A request that was just sent, as a line of the history. */
const summaryOf = (r: ApiRequest): ApiSummary => ({
  ...r, updated_at: r.created_at, version: null, view_url: null, not_built: false, provider: r.runs.at(-1)?.provider ?? null, model: r.runs.at(-1)?.model ?? null,
});

/** How long the shape of the next site is seen: as long as the window over it takes to go. */
const TURN_MS = 600;

/** An empty conversation. Message and card ids go on counting, so late answers cannot hit new ones. */
const blank = (): Partial<WorkspaceState> => ({
  messages: [], cards: [], logs: [], history: [], request: null, openId: null, draft: '', splitting: false,
  shipping: false, ship: 'idle', ready: false, awaiting: null, stopped: false, mode: 'live', previewUrl: null, toast: null, open: {}, fit: null, sure: false, restore: null,
  logOpen: null, checks: idleChecks(), phase: null, offerAgent: false, fixing: [],
});

/** What the site's history says about its live versions. */
function facts(requests: ApiSummary[]): Partial<WorkspaceState> {
  const versions = versionsOf(requests);
  const deployments: Deployment[] = requests.filter((r) => versions.has(r.id))
    .map((r) => ({ v: versions.get(r.id) as number, id: r.id, title: r.text, who: me().short, at: Date.parse(r.updated_at), url: r.view_url ?? undefined }))
    .sort((a, b) => b.v - a.v);
  return { requests, deployments, version: deployments.length, reqId: requests.length };
}

/** The site opened last in this browser, separately for each person. */
const siteKey = () => { const s = useSession.getState(); return 'pass-site' + (s.status === 'in' ? ':' + s.user.id : ''); };
const lastSite = () => { try { return localStorage.getItem(siteKey()); } catch { return null; } };
const rememberSite = (id: string) => { try { localStorage.setItem(siteKey(), id); } catch { /* not remembered */ } };

/** `replace` overwrites a file that the user has changed. */
export type AgentStep = 'enable' | 'replace';
const AGENT_STEPS: Record<AgentStep, (siteId: string) => Promise<ApiAgent>> = { enable: client.enableAgent, replace: client.replaceAgentFile };
/** The person says that this secret is in the repository. */
export type KeySaid = { provider: string; auth: string };

/** A site as it was left: its screen, and the work that was being followed there. */
type Left = { screen: Partial<WorkspaceState>; job: Job | null; draft: Job | null; /** Its request had not arrived yet. */ unread: boolean };

const screenOf = (s: WorkspaceState): Partial<WorkspaceState> => ({
  messages: s.messages, cards: s.cards, logs: s.logs, history: s.history, request: s.request, openId: s.openId, draft: s.draft,
  splitting: s.splitting, shipping: s.shipping, ship: s.shipping ? 'busy' : 'idle', ready: s.ready, awaiting: s.awaiting, stopped: s.stopped,
  mode: s.mode, previewUrl: s.previewUrl, open: s.open, checks: s.checks, phase: s.phase, offerAgent: s.offerAgent, worker: s.worker,
  fit: s.fit, sure: s.sure, restore: s.restore, fixing: s.fixing, auditShown: s.auditShown,
});

/** The same news about a request. */
const sameNews = (a: ApiRequest, b: ApiRequest) => a.status === b.status && a.stopping === b.stopping && a.events.length === b.events.length
  && a.preview_url === b.preview_url && a.run_url === b.run_url;
/** Which draft of the request a diff belongs to. */
const draftOf = (r: ApiRequest) => r.id + ':' + r.events.filter((e) => DRAFT_DONE.test(e.text)).length;

function remember<T>(map: Map<string, T>, key: string, value: T) {
  map.delete(key);
  map.set(key, value);
  if (map.size > MAX_SEEN) map.delete(map.keys().next().value as string);
}

export type ApiEngine = Engine & {
  /** Sites, then the last opened one, ready for a new request. */
  load(): Promise<void>;
  /** Once more what could not be loaded. */
  loadAgain(): Promise<void>;
  /** The pointer is on it: read it now, so that a click finds it here. */
  expectSite(id: string): void;
  expectRequest(id: string): void;
  openSite(id: string): Promise<void>;
  openRequest(id: string): Promise<void>;
  /** Connect a repository, or change the address of a connected one. Throws with a reason to show. */
  /** Both change the backend, and return what shows the change on screen. */
  connectSite(input: SiteInput): Promise<() => void>;
  removeSite(id: string): Promise<() => void>;
  /** Which model gets the next message on the open site. */
  pickModel(provider: string, model: string): void;
  pickEffort(effort: string): void;
  /** Look at the agents' setup on the open site, or take its next step. The answer is in the store too; null: it failed. */
  askAgent(what?: AgentStep | KeySaid): Promise<ApiAgent | null>;
  /** Read what is known about how AI search reads the open site. */
  askGeo(): Promise<void>;
  /** Have the live site checked now. Throws with a reason to show. */
  checkGeo(): Promise<void>;
  /** Start a full audit, stop it, or repeat what has failed. All throw with a reason to show. */
  startAudit(customers: Customers, olostep: boolean): Promise<void>;
  stopAudit(): Promise<void>;
  retryAudit(): Promise<void>;
  /** Google and AI assistants. All throw with a reason to show. `credits`: the limit that the person has seen. */
  sayOlostep(): Promise<void>;
  saveQuestions(questions: { id?: string; text: string; query: string }[]): Promise<void>;
  confirmNames(names: string[]): Promise<void>;
  checkAnswers(credits: number): Promise<void>;
  retryAnswers(credits: number): Promise<void>;
  stopAnswers(): Promise<void>;
  getAnswers(): Promise<ApiCellText[]>;
  /** What only the owner knows, so that an agent can fix it. Throws with a reason to show. */
  answerFinding(id: string, answers: string[]): Promise<void>;
  hideFinding(id: string, hidden: boolean): Promise<void>;
  /** Have findings fixed, always in a new request. `text` is what the chat shows. */
  fixFindings(ids: string[], text: string): void;
  /** The request on screen once more, with the findings that it was to fix. */
  runAgain(): void;
  /** What going back to a version undoes. Throws with a reason to show. */
  planRestore(to: string | null): Promise<ApiRestorePlan>;
  /** Go back to it, as confirmed. Returns what shows it on screen. */
  startRestore(to: string | null, head: string): Promise<() => void>;
  /** A merged version did not come up: look at the hosting once more. */
  recheck(): void;
  /** Have the draft made again on the site as it is now. */
  updateDraft(): void;
  /** Whether the draft on screen still goes with the site. */
  checkFit(): Promise<void>;
  /** Now and then: catch up with requests that run in the background. */
  tick(): void;
};

const level = (l: string): LogLevel => (l === 'error' || l === 'warn' ? l : 'info');

/** Log source for a backend event, matching the filters in the Logs window. */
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

/** A GitHub compare entry as a hunk for the Changes window. */
function hunk(f: ApiFileChange): DiffHunk {
  const stats = ['+' + f.additions, f.deletions ? '−' + f.deletions : ''].filter(Boolean).join(' ');
  const lines: [DiffSign, string][] = [];
  let is: DiffHunk['is'];
  for (const raw of f.patch ? f.patch.split('\n').slice(0, MAX_DIFF_LINES) : []) {
    const sign = raw[0];
    const head = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(raw);
    if (head) {
      if (head[1] === '0' && head[2] === '0') is = 'new';
      else if (head[3] === '0' && head[4] === '0') is = 'gone';
      lines.push(['@', head[3]]);
    } else if (sign === '+' || sign === '-') lines.push([sign, raw.slice(1)]);
    else if (sign === ' ' || !raw) lines.push([' ', raw.slice(1)]); // anything else is “\ No newline at end of file”
  }
  return { file: f.filename, stats, lines, is, build: f.build };
}

export function createApiEngine(outer: StoreApi): ApiEngine {
  /** The state while many changes are made at once; the screen gets only the last one. */
  let buffer: WorkspaceState | null = null;
  const get = () => buffer ?? outer.get();
  const set: StoreApi['set'] = (next) => {
    if (buffer) buffer = { ...buffer, ...(typeof next === 'function' ? next(buffer) : next) }; else outer.set(next);
  };
  const atOnce = (work: () => void) => {
    if (buffer) { work(); return; }
    buffer = outer.get();
    try { work(); } finally {
      const done = buffer;
      buffer = null;
      outer.set(done);
    }
  };
  const store: StoreApi = { get, set };

  const left = new Map<string, Left>();
  const lists = new Map<string, ApiSummary[]>();
  const agents = new Map<string, ApiAgent>();
  const geos = new Map<string, ApiGeo>();
  const versions = new Map<string, number>();
  const seen = new Map<string, ApiRequest>();
  const diffs = new Map<string, ApiFileChange[]>();

  /** Visitors see version `v`. The pages opened before that show the old site. */
  const published = (siteId: string, v: number) => {
    const known = versions.get(siteId);
    if (known != null && v <= known) return;
    versions.set(siteId, v);
    if (known == null) return;
    set((s) => ({ reloads: { ...s.reloads, [siteId]: (s.reloads[siteId] ?? 0) + 1 } }));
    if (siteId === get().siteId) void askGeo(); // whatever went live, the site is checked after it
  };
  /** The history of a site, as the backend has just told it. */
  const learn = (siteId: string, requests: ApiSummary[]) => {
    lists.set(siteId, requests);
    published(siteId, versionsOf(requests).size);
    return facts(requests);
  };
  const read = async (id: string) => {
    const r = await client.getRequest(id);
    remember(seen, id, r);
    return r;
  };

  /** The moment being replayed; null when things happen now. */
  let clock: number | null = null;
  const live = createLiveEngine(store, () => clock ?? Date.now());
  /** Goes up when the screen turns to something else: answers to earlier loads are then dropped. */
  let turn = 0;
  let refreshes = 0;
  let job: Job | null = null;
  /** Answers about the setup: a slow one must not replace a newer one. */
  let agentTurn = 0;
  let agentBusy = false;
  /** The same for the GEO check, and when to ask about it again. */
  let geoTurn = 0;
  let geoTimer: ReturnType<typeof setTimeout> | undefined;
  /** The finished job whose draft is under review: what Approve ships. */
  let draft: Job | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  /** Forget the running job. Polls still in flight see a different job and drop their result. */
  const drop = () => {
    job = null;
    if (timer) { clearTimeout(timer); timer = null; }
  };

  const fail = (j: Job, text: string, actions?: Action[]) => {
    if (job !== j) return;
    drop();
    if (j.shipping) {
      // The backend carries on without us, and approving twice is safe.
      live.ingest({ type: 'ship.failed', text: sentence(text) + ' The deploy may still be running. Approve again to check on it.' });
      return;
    }
    set({ phase: 'failed' });
    live.ingest({ type: 'failed', text, keepDraft: j.revision, actions });
    if (j.revision) draft = j;
  };

  /** Who works on it, “Codex”, and with what, “Codex GPT-6.2 Sol”. */
  const agentOf = (j: Job) => agentName(get().catalogue, j.run?.provider ?? CLAUDE);
  const byOf = (j: Job) => (j.run ? fullName(get().catalogue, j.run.provider, j.run.model) : undefined);
  const providerIn = (j: Job) => providerOf(get().catalogue, j.run?.provider ?? CLAUDE);

  function plan(j: Job) {
    if (j.cardId != null) return;
    if (!j.revision) live.ingest({ type: 'think.done', lines: j.thoughts.length ? j.thoughts : undefined });
    j.cardId = get().next;
    live.ingest({
      type: 'plan',
      revision: j.revision,
      by: byOf(j),
      text: j.revision ? 'Updating the draft:' : 'One task, on a draft branch:',
      tasks: [{ title: j.text, file: j.file, agent: agentOf(j).toLowerCase() }],
    });
  }

  /** The task of the plan is being worked on. */
  function begin(j: Job) {
    plan(j);
    if (j.started) return;
    j.started = true;
    live.ingest({ type: 'task.start', cardId: j.cardId as number, pace: paceOf(providerIn(j), j.run?.model ?? null, j.run?.effort ?? null) });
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
    if (STARTED.test(e.text)) begin(j);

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
    } else if (e.text === 'Repository checked out') {
      j.workFrom = clock ?? Date.now();
      done(cardId, 'Project downloaded', 'work');
    } else if (FINISHED_WORK.test(e.text)) {
      worked(j, cardId);
    } else if (/^Committed /.test(e.text)) {
      worked(j, cardId); // GitHub may be done before anybody has asked how far the agent is
      done(cardId, e.text.replace(/^Committed/, 'Commit'), 'deploy');
    } else if (/^Preview deployment started/.test(e.text)) {
      done(cardId, e.text, 'build');
    } else if (e.text === 'Preview ready') {
      live.ingest({ type: 'task.step', cardId, step: { type: 'check', text: 'Preview deployed' } });
    }
  }

  /** A real step of the run is over, and the next stage begins. */
  function done(cardId: number, text: string, starts: Stage) {
    live.ingest({ type: 'task.step', cardId, step: { type: 'check', text, starts } });
  }

  function worked(j: Job, cardId: number) {
    if (j.worked) return;
    j.worked = true;
    // Only what this browser has seen from start to end says how long it took.
    if (clock == null && !j.resumed && j.workFrom != null) learnPace(providerIn(j), j.run?.model ?? null, j.run?.effort ?? null, (Date.now() - j.workFrom) / 1000);
    done(cardId, agentOf(j) + ' finished', 'save');
  }

  function shipped(r: ApiRequest) {
    if (r.status === 'live') {
      draft = null;
      published(get().siteId as string, get().version + 1);
      live.ingest({ type: 'deployed', v: get().version + 1 });
      return;
    }
    const err = inOrder(r).reverse().find((e) => e.level === 'error');
    const why = err ? err.text : 'the request is ' + r.status;
    if (r.restore) { notRestored(r, why); return; }
    live.ingest(shipFailure(why, r.status === 'failed'));
  }

  /** `news`: it has just happened, so the person is asked again at once. */
  function notRestored(r: ApiRequest, why: string, news = true) {
    const mixed = MISMATCH.test(why);
    const actions: Action[] = r.merged && !mixed ? ['recheck', 'versions'] : ['restore', 'versions'];
    live.ingest({ type: 'restore.failed', text: sentence(why) + (mixed ? ' Visitors may already see it like that.' : r.merged ? ' The files are back, but visitors may not see them yet.' : ''), actions });
    if (news && MOVED.test(why)) set((s) => ({ target: s.restore && targetNamed(s.requests, s.restore.name) }));
  }

  function finish(j: Job, r: ApiRequest) {
    drop();
    if (j.shipping) shipped(r);
    else if (r.status === 'failed' || r.status === 'stopped' || r.status === 'unchanged') notDone(r);
    else {
      // A change that came to nothing also ends in review: with the draft from before it.
      const last = inOrder(r).reverse().find((e) => gaveUp(e) || DRAFT_DONE.test(e.text));
      if (last && gaveUp(last)) draftKept(j, r, last); else draftReady(j, r);
    }
    void refresh();
    void askGeo(); // findings go along with their request, and a change that went live is checked
    void checkFit();
    if (!j.shipping && get().stopped) void askAgent().then(() => { if (get().stopped && get().phase === 'failed') offer(); });
    else if (j.revision) void askAgent();
  }

  function notDone(r: ApiRequest) {
    const href = r.run_url ?? undefined;
    if (r.status === 'stopped') { live.ingest({ type: 'stopped', href }); return; }
    if (r.status === 'unchanged') { live.ingest({ type: 'unchanged', href, actions: wayOn() }); return; }
    const err = inOrder(r).reverse().find((e) => e.level === 'error');
    live.ingest({ type: 'failed', text: err ? err.text : 'the request was ' + r.status, href });
  }

  /** After “Nothing changed”. Without versions there is nothing to open. */
  const wayOn = (): Action[] => (get().requests.some((x) => x.merged) ? ['versions', 'edit'] : ['edit']);

  function draftKept(j: Job, r: ApiRequest, e: ApiEvent) {
    const href = r.run_url ?? undefined;
    if (e.text === UNCHANGED) live.ingest({ type: 'unchanged', href, keepDraft: true, actions: wayOn() });
    else live.ingest(e.level === 'error' ? { type: 'failed', text: e.text, href, keepDraft: true } : { type: 'stopped', href, keepDraft: true });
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
    void changes(r, cardId);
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
      by: byOf(j),
    });
  }

  /** Files the draft changed, for the Changes window and the draft card. */
  async function changes(r: ApiRequest, cardId: number) {
    const key = draftOf(r);
    let files: ApiFileChange[];
    try {
      files = diffs.get(key) ?? await client.getChanges(r.id);
    } catch (err) {
      if (!get().cards.some((c) => c.id === cardId)) return; // another request is on screen
      live.ingest({ type: 'log', src: 'pass', text: 'Could not load changes · ' + (err instanceof Error ? err.message : String(err)), lvl: 'warn' });
      return;
    }
    if (!files.length) return;
    remember(diffs, key, files);
    if (!get().cards.some((c) => c.id === cardId)) return;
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
        r = await read(j.id);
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
        r = r ? await read(id) : await client.stopRequest(id);
        remember(seen, id, r);
        errors = 0;
      } catch (err) {
        errors++;
        failure = message(err);
      }
      if (!r || r.stopping) await new Promise((next) => setTimeout(next, POLL_MS));
    }
    void refresh();
    void askGeo();
    const last = r && inOrder(r).reverse().find((e) => gaveUp(e) || DRAFT_DONE.test(e.text));
    const asShown = !!last && last.text === 'Stopped';
    // It had ended by itself just before, or Stop did not get through: show what is really there.
    if (!asShown && !job && get().openId === id) {
      await show(id);
      if (!r) live.ingest({ type: 'note', text: 'Couldn’t stop ' + agentOf(j) + ': ' + sentence(failure) + ' Press ■ again, or cancel the run on GitHub.' });
    }
    return asShown;
  }

  /** Show a stored request: its events run through the same code as live ones, at their own times. */
  function replay(r: ApiRequest) {
    if (r.restore) { replayRestore(r); return; }
    const { requests } = get();
    // Counted from the end: a request from before Claude has no run of its own, only its later changes do.
    let changesLeft = r.events.filter((e) => REVISION.test(e.text)).length;
    const runNow = () => {
      const run = r.runs[r.runs.length - 1 - changesLeft] ?? null;
      set({ worker: run?.provider ?? CLAUDE });
      return run;
    };
    let j = newJob(r.text, { id: r.id, run: runNow(), resumed: true });
    let phase: 'work' | 'ready' | 'shipping' | 'live' = 'work';
    let merged = false;
    let kept = false; // a draft is there, and the work is a change to it
    set({ phase: r.status, fixing: r.finding_ids });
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
          j = newJob(revision[1], { revision: true, id: r.id, run: runNow(), seen: j.seen, resumed: true });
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
          live.ingest(shipFailure(e.text, merged));
        } else if (e.text.startsWith('Merged PR')) merged = true;
        else if (e.text.startsWith('Production is live')) {
          phase = 'live';
          live.ingest({ type: 'deployed', v: versionsOf(requests).get(r.id) ?? get().version + 1 });
        }
      }
      if (phase === 'work') {
        if (r.status === 'failed' || r.status === 'stopped' || r.status === 'unchanged') notDone(r);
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
    void checkFit();
    // Replaying a deploy counted it once more; the history knows better. Its result is no news either.
    set({ ...facts(requests), openId: r.id, toast: null, ship: get().shipping ? 'busy' : 'idle', now: Date.now(), still: get().mc });
  }

  /** The same for going back to a version: only its publishing is there to show. */
  function replayRestore(r: ApiRequest) {
    const { requests } = get();
    const j = newJob(r.text, { id: r.id, shipping: true });
    const events = inOrder(r);
    set({ phase: r.status });
    try {
      clock = Date.parse(r.created_at);
      set({ reqId: Math.max(0, requests.length - 1 - requests.findIndex((x) => x.id === r.id)) });
      live.ingest({ type: 'restore.start', text: r.text, name: r.text.replace(/^Back to /, '') });
      for (const e of events) {
        clock = Date.parse(e.ts);
        j.seen.add(e.id);
        apply(j, e);
      }
      if (r.status === 'deploying') { job = j; poll(j); } else if (r.status === 'live') {
        live.ingest({ type: 'deployed', v: versionsOf(requests).get(r.id) ?? get().version + 1 });
      } else notRestored(r, events.findLast((e) => e.level === 'error')?.text ?? 'It did not work out', false);
    } finally {
      clock = null;
    }
    set({ ...facts(requests), openId: r.id, toast: null, ship: get().shipping ? 'busy' : 'idle', now: Date.now(), still: get().mc });
  }

  /** The request on screen has moved on. It is told anew under the same ids, so only what is new changes on screen. */
  function renew(r: ApiRequest) {
    atOnce(() => {
      const was = get();
      const first = was.messages[0];
      const card = was.cards.find((c) => c.reqId === was.request?.id);
      drop();
      draft = null;
      set({
        ...blank(), draft: was.draft, open: was.open, offerAgent: was.offerAgent, fit: was.fit,
        mc: first ? first.id - 1 : was.mc, next: card ? card.id : was.next, lid: was.logs.length ? was.logs[0].id - 1 : was.lid,
      });
      replay(r);
      const now = get();
      const mc = Math.max(was.mc, now.mc);
      set({
        mc, still: mc, next: Math.max(was.next, now.next), lid: Math.max(was.lid, now.lid),
        load: 'ready', mode: was.ready && now.ready ? was.mode : now.mode,
      });
    });
  }

  /** Empty the screen for something else. The returned check says whether it is still what the screen shows. */
  function turnTo(next: Partial<WorkspaceState>) {
    drop();
    draft = null;
    const t = ++turn;
    set({ ...blank(), turning: false, ...next });
    return () => t === turn;
  }

  async function openRequest(id: string) {
    if (id === get().openId && !get().stopped && get().load === 'ready') return;
    await show(id);
  }

  async function show(id: string) {
    const known = seen.get(id);
    let current = () => true;
    atOnce(() => {
      current = turnTo({ openId: id, load: 'loading' });
      if (known) { replay(known); set({ load: 'ready' }); }
    });
    const mine = job, shown = get().request;
    let r: ApiRequest;
    try {
      r = await read(id);
    } catch (err) {
      if (current() && !known) set({ load: { error: message(err) } });
      return;
    }
    if (!current()) return;
    if (get().requests.find((x) => x.id === id)?.status !== r.status) void refresh(); // it has gone on since the list was read
    if (!known) atOnce(() => { replay(r); set({ load: 'ready' }); });
    // Something done here in the meantime goes first.
    else if (job === mine && get().request === shown && !sameNews(known, r)) renew(r);
  }

  /** The chosen agent can't work on the open site yet, so far as anybody has looked. */
  const notReady = () => { const { agent, choice } = get(); return missing(agent, choice.provider) !== null; };
  const offer = () => { if (notReady()) set({ offerAgent: true }); };

  /** The next message goes with this. An offer to set up another agent has then had its day. */
  function choose(choice: Choice) {
    const { siteId } = get();
    if (!siteId) return;
    rememberChoice(siteId, choice);
    set({ choice });
    if (!notReady()) set({ offerAgent: false });
  }

  /**
   * One provider with a key is enough. Whoever has just added a key wants to use it, and who has never chosen starts
   * with what is there. Nothing else goes over to another provider by itself: that would be another bill.
   */
  function settle(agent: ApiAgent, added: string | undefined, first: boolean) {
    const { siteId, catalogue, choice } = get();
    if (!siteId || missing(agent, choice.provider) !== 'key') return;
    const to = added ?? (first && !hasChosen(siteId) ? agent.providers.find((p) => p.ready)?.id : undefined);
    if (!to || !keyOf(agent, to)?.ready) return;
    if (added) choose(choiceOf(catalogue, to)); else set({ choice: choiceOf(catalogue, to) });
  }

  async function askAgent(what?: AgentStep | KeySaid): Promise<ApiAgent | null> {
    const { siteId } = get();
    if (!siteId || (agentBusy && !what)) return null; // the answer to a click is on its way
    const n = ++agentTurn;
    if (what) agentBusy = true;
    const key = typeof what === 'object' ? what : undefined;
    const first = !agents.has(siteId);
    try {
      const agent = key ? await client.confirmKey(siteId, key) : await (what ? AGENT_STEPS[what as AgentStep] : client.getAgent)(siteId);
      if (n === agentTurn || siteId !== get().siteId) agents.set(siteId, agent);
      if (n === agentTurn) {
        set({ agent, agentError: '' });
        settle(agent, key?.provider, first);
        if (!notReady()) set({ offerAgent: false });
      }
      return agent;
    } catch (err) {
      if (n === agentTurn) set({ agentError: message(err) });
      return null;
    } finally {
      if (what) agentBusy = false;
    }
  }

  /** Put the answer on screen, and ask again for as long as the site is being read. */
  function showGeo(siteId: string, geo: ApiGeo) {
    const before = geos.get(siteId);
    const failed = auditing(before ?? null) && geo.run?.status === 'failed';
    geos.set(siteId, geo);
    if (siteId !== get().siteId) return;
    if (failed) void askAgent(); // the key may be what was wrong
    // An audit that goes on, or was over a moment ago, is news to whoever has just opened the page.
    if (geo.run && geo.run.id !== before?.run?.id && (auditing(geo) || (!before && isFresh(geo.run, Date.now())))) set({ auditShown: geo.run.id });
    set({ geo, geoError: '' });
    clearTimeout(geoTimer);
    const wait = geoPause(geo);
    if (wait !== null) geoTimer = setTimeout(() => void askGeo(), wait);
  }

  async function askGeo() {
    const { siteId } = get();
    if (!siteId) return;
    const n = ++geoTurn;
    try {
      const geo = await client.getGeo(siteId);
      if (n === geoTurn) showGeo(siteId, geo);
    } catch (err) {
      if (n !== geoTurn) return;
      set({ geoError: message(err) });
      clearTimeout(geoTimer);
      if (geoPause(get().geo) !== null) geoTimer = setTimeout(() => void askGeo(), MAX_POLL_MS);
    }
  }

  async function changeGeo(change: (siteId: string) => Promise<ApiGeo>) {
    const { siteId } = get();
    if (!siteId) return;
    const n = ++geoTurn; // an answer from before the press must not take “Checking” away again
    try {
      const geo = await change(siteId);
      if (n === geoTurn) showGeo(siteId, geo); else void askGeo();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'agent_not_ready') void askAgent();
      void askGeo(); // the answer that was on its way has been thrown away, and with it the next look
      throw err;
    }
  }

  /** The draft on screen stays in the history, and what is typed stays in the field. */
  function fixFindings(ids: string[], text: string) {
    const was = get();
    if (!ids.length || !was.siteId || was.load !== 'ready' || derive(was).busy) return;
    if (notReady()) { set({ offerAgent: true }); return; }
    clearScreen();
    if (get().request) return;
    set({ draft: was.draft, geoPicked: null });
    submit(text, ids);
  }

  const labels = (site: ApiSite) => {
    const { name, host } = siteLabel(site);
    return { siteName: name, siteHost: host, prodUrl: site.production_url };
  };

  /** Keep the open site as it is, for when somebody comes back to it. */
  function leave() {
    const s = get();
    const { siteId } = s;
    if (!siteId || !s.sites.some((x) => x.id === siteId)) return; // none, or just removed
    if (s.load === 'ready') {
      lists.set(siteId, s.requests);
      left.set(siteId, { screen: screenOf(s), job, draft, unread: false });
    } else if (s.openId) left.set(siteId, { screen: { openId: s.openId }, job: null, draft: null, unread: true });
  }

  /** A site opens as it was left, or with a new request when it was not open since the page was loaded. */
  async function showSite(site: ApiSite) {
    if (site.id !== get().siteId) leave();
    rememberSite(site.id);
    const was = left.get(site.id);
    const known = lists.get(site.id);
    left.delete(site.id);
    const current = turnTo({
      ...facts(known ?? []), ...labels(site), siteId: site.id, choice: lastChoice(site.id, get().catalogue), navQ: '', load: known ? 'ready' : 'loading',
      agent: agents.get(site.id) ?? null, agentError: '', geo: geos.get(site.id) ?? null, geoError: '', geoPicked: null, auditShown: null, now: Date.now(), still: get().mc, ...was?.screen,
    });
    job = was?.job ?? null;
    draft = was?.draft ?? null;
    agentBusy = false;
    void askAgent();
    void askGeo();
    void checkFit();
    if (was?.unread) { void refresh(); await show(was.screen.openId as string); return; }

    const mine = job, shown = get().request;
    const untouched = () => current() && job === mine && get().request === shown;
    try {
      const requests = await client.listRequests(site.id);
      if (!current()) return;
      if (!untouched()) void refresh(); // something was sent meanwhile, and this list may not have it
      else set({ ...learn(site.id, requests), load: 'ready' });
      if (shown) await catchUp(mine, known, requests, untouched);
    } catch (err) {
      if (!current()) return;
      if (!known) set({ load: { error: message(err) } });
      else if (mine && job === mine) poll(mine); // it says so itself when the backend stays away
    }
    void readAhead();
  }

  /** What happened to the request on screen while another site was open. */
  async function catchUp(mine: Job | null, known: ApiSummary[] | undefined, requests: ApiSummary[], untouched: () => boolean) {
    const sent = mine?.sent ? await mine.sent : null;
    const id = get().openId ?? mine?.id ?? sent;
    if (!untouched()) return;
    if (!id) {
      // It never got there: the text goes back into the field, or the ticks to their findings.
      if (mine) { drop(); set((s) => ({ ...blank(), ...(mine.findings.length ? { draft: s.draft, geoPicked: mine.findings } : { draft: mine.text }) })); }
      return;
    }
    const before = known?.find((x) => x.id === id), now = requests.find((x) => x.id === id);
    if (!mine && before && now && before.status === now.status && before.stopping === now.stopping && before.updated_at === now.updated_at) return;
    const r = await read(id);
    if (!untouched()) return;
    renew(r);
    if (mine?.revision && mine.sent && !sent && !get().draft) set({ draft: mine.text });
  }

  /** The histories of the other sites, so that each opens at once. */
  async function readAhead() {
    for (const { id } of get().sites.slice(0, MAX_AHEAD)) {
      if (lists.has(id)) continue;
      try {
        const requests = await client.listRequests(id);
        if (!lists.has(id)) learn(id, requests);
      } catch { return; } // it is read when it is opened
    }
  }

  async function expectRequest(id: string) {
    try {
      const r = seen.get(id) ?? await read(id);
      const key = draftOf(r);
      if (diffs.has(key) || !r.events.some((e) => DRAFT_DONE.test(e.text))) return;
      const files = await client.getChanges(id);
      if (files.length) remember(diffs, key, files);
    } catch { /* it is read when it is opened */ }
  }

  async function openSite(id: string) {
    const site = get().sites.find((x) => x.id === id);
    if (site && id !== get().siteId) await showSite(site);
  }

  const NO_SITE: Partial<WorkspaceState> = { ...facts([]), siteId: null, siteName: '', siteHost: '', prodUrl: null, agent: null, agentError: '', geo: null, geoError: '', geoPicked: null, auditShown: null, load: 'ready' };

  /** Another site in the place of the open one, or none. Its shape is seen first, for a moment or until it has loaded. */
  function turnToSite(site: ApiSite | undefined) {
    if (site) void showSite(site); else turnTo(NO_SITE);
    set({ turning: true });
    const t = turn;
    const end = () => {
      if (t !== turn) return; // something else was opened, which has ended this
      if (get().load === 'loading') setTimeout(end, 50); else set({ turning: false });
    };
    setTimeout(end, TURN_MS);
  }

  async function load() {
    const current = turnTo({ load: 'loading' });
    try {
      const [sites, catalogue] = await Promise.all([client.getSites(), client.getCatalogue()]);
      if (!current()) return;
      set({ sites, catalogue });
      const last = lastSite();
      const site = sites.find((x) => x.id === last) ?? sites[0];
      if (site) await showSite(site);
      else set(NO_SITE);
    } catch (err) {
      if (current()) set({ load: { error: message(err) } });
    }
  }

  async function loadAgain() {
    const { sites, siteId, openId } = get();
    const site = sites.find((x) => x.id === siteId);
    if (!site) await load(); else if (openId) await show(openId); else await showSite(site);
  }

  async function connectSite(input: SiteInput) {
    const site = await client.connectSite(input);
    return () => atOnce(() => {
      const known = get().sites.some((x) => x.id === site.id);
      set((s) => ({ sites: known ? s.sites.map((x) => (x.id === site.id ? site : x)) : s.sites.concat(site) }));
      if (site.id === get().siteId) { set(labels(site)); void askGeo(); } // another address is another site to check
      else if (known) void showSite(site);
      else turnToSite(site);
    });
  }

  async function removeSite(id: string) {
    await client.deleteSite(id);
    return () => atOnce(() => {
      forgetChoice(id);
      left.delete(id);
      lists.delete(id);
      geos.delete(id);
      const at = get().sites.findIndex((x) => x.id === id);
      const sites = get().sites.filter((x) => x.id !== id);
      set({ sites });
      if (id === get().siteId) turnToSite(sites[Math.max(0, Math.min(at, sites.length - 1))]); // the one that takes its place in the list
    });
  }

  /** Bring the history up to date. A failure is left for the next time. */
  async function refresh() {
    const { siteId } = get();
    if (!siteId) return;
    const n = ++refreshes;
    try {
      const requests = await client.listRequests(siteId);
      if (n === refreshes && siteId === get().siteId) set(learn(siteId, requests));
    } catch { /* next time */ }
  }

  /** Ask how the draft on screen goes with the site. The backend looks once more when it is approved. */
  async function checkFit() {
    await null; // the draft may be put on screen right after this call
    const mine = draft, { siteId } = get();
    if (!mine?.id || !get().ready || get().shipping) return;
    try {
      const fit = await client.getDraft(mine.id);
      if (draft === mine && siteId === get().siteId && get().ready && !get().shipping) set({ fit });
    } catch { /* it is looked at when the draft is approved */ }
  }

  async function startRestore(to: string | null, head: string) {
    const siteId = get().siteId as string;
    const r = await client.restore(siteId, to, head);
    return () => {
      if (siteId !== get().siteId) return;
      const { draft: typed } = get();
      set((s) => ({ requests: [summaryOf(r), ...s.requests.filter((x) => x.id !== r.id)] }));
      remember(seen, r.id, r);
      void show(r.id);
      set({ draft: typed });
    };
  }

  async function recheck() {
    const { openId, restore, shipping } = get();
    if (!openId || !restore || shipping) return;
    try {
      const r = await client.approveRequest(openId);
      if (get().openId !== openId) return;
      remember(seen, r.id, r);
      renew(r);
      void refresh();
      void askGeo();
    } catch (err) {
      if (get().openId === openId) live.ingest({ type: 'note', text: 'Couldn’t check again: ' + sentence(message(err)) });
    }
  }

  function updateDraft() {
    const before = get();
    if (!draft || !before.ready || derive(before).busy) return;
    if (notReady()) { set({ offerAgent: true }); return; }
    live.submit(UPDATE);
    set({ draft: before.draft }); // what is typed was not sent
    void start(UPDATE, before, true);
  }

  async function approve(sure = false) {
    const s = get();
    if (!draft || !s.ready || s.shipping) return;
    if (s.fit?.changed && !sure) { set({ sure: true }); return; }
    const j: Job = { ...draft, seen: new Set(draft.seen), errors: 0, shipping: true, resumed: false, delay: POLL_MS };
    drop();
    job = j;
    live.ingest({ type: 'ship.start' });
    const asShown = await woundUp(j.id);
    if (job !== j) return;
    if (!asShown) { await show(j.id as string); return; } // the draft is not the one on screen
    try {
      await client.approveRequest(j.id as string, sure ? s.fit?.head : undefined);
      void askGeo(); // its findings are on their way too
      if (job === j) poll(j);
    } catch (err) {
      if (job !== j) return;
      drop();
      if (err instanceof ApiError && err.code === 'site_changed') {
        // Nothing was started. Ask, now that it is known.
        set({ shipping: false, ship: 'idle', sure: true, fit: { changed: true, conflict: false, head: err.head ?? '' } });
        live.ingest({ type: 'log', src: 'deploy', text: 'Not published yet · the site has changed since the preview', lvl: 'warn' });
        void checkFit();
        return;
      }
      live.ingest({ type: 'ship.failed', text: 'Couldn’t approve the draft: ' + sentence(message(err)) });
    }
  }

  /** Send a request, or a change to the draft under review. `before` is the screen without it. `findings`: what it is to fix. */
  async function start(text: string, before: WorkspaceState, update = false, findings: string[] = []) {
    drop();
    const kept = before.ready && !findings.length ? draft : null;
    draft = null;
    const siteId = get().siteId as string;
    const { choice } = before;
    rememberChoice(siteId, choice);
    const j = newJob(text, kept ? { revision: true, id: kept.id, run: choice } : { run: choice, findings });
    job = j;
    set({ phase: 'queued', offerAgent: false, worker: choice.provider, ...(kept ? {} : { openId: null, fixing: findings }) });
    const shown = get().request;
    const send = async () => {
      if (!kept) return client.createRequest(siteId, text, choice, findings);
      // A run that was just stopped may still hold the draft's branch.
      const asShown = await woundUp(kept.id);
      if (job !== j) return null; // stopped before it was sent
      if (!asShown) { await show(kept.id as string); set({ draft: text }); return null; }
      return client.reviseRequest(kept.id as string, text, choice, update);
    };
    try {
      const sending = send();
      j.sent = sending.then((r) => r && r.id, () => null);
      const r = await sending;
      if (!r) return;
      if (!kept && get().request === shown) set({ openId: r.id });
      if (get().siteId === siteId && !kept) set((s) => ({ requests: [summaryOf(r), ...s.requests.filter((x) => x.id !== r.id)] }));
      void askGeo();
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
        // Nothing was started. Take the message back into the field and offer to set the agent up.
        drop();
        const { messages, cards, history, request, ready, stopped, mode, previewUrl, checks, phase, openId, reqId, worker, fixing } = before;
        // What the GEO window sends was not typed, so it does not go into the field.
        const back = findings.length ? { draft: get().draft, geoPicked: findings } : { draft: text };
        set({ messages, cards, history, request, ready, stopped, mode, previewUrl, checks, phase, openId, reqId, worker, fixing, splitting: false, ...back });
        await askAgent();
        offer();
        return;
      }
      // The list has changed since. The same once more would be refused again.
      const gone = err instanceof ApiError && !!err.code?.startsWith('findings_');
      fail(j, message(err), gone ? ['edit'] : undefined);
      if (findings.length) void askGeo();
      if (kept) draft = kept;
    }
  }

  /** `findings`: what it is to fix. Such a text was not typed, so the field stays as it is. */
  function submit(raw: string, findings: string[] = []) {
    const before = get();
    const typed = findings.length ? { draft: before.draft } : {};
    const text = raw.trim();
    if (!text || !before.siteId || before.load !== 'ready') return;
    if (derive(before).busy) return;
    if (notReady()) { set({ draft: text, ...typed, offerAgent: true }); return; }
    live.submit(text);
    set(typed);
    if (get().messages !== before.messages) void start(text, before, false, findings);
  }

  /** The chat, ready for a new request. Nothing happens while the one on screen is worked on. */
  function clearScreen() {
    if (get().load !== 'ready') return;
    live.newSession();
    if (!get().request) { drop(); draft = null; set({ openId: null, phase: null, offerAgent: false, fixing: [] }); }
  }

  return {
    ...live,
    submit: (text) => submit(text),
    revise: (text) => submit(text),
    answer: (opt) => (typeof opt === 'string' ? submit(opt) : live.answer(opt)),
    // Once approved there is nothing to stop: the draft may already be merged.
    stop: () => { if (job && !get().shipping) halted(job); },
    approve: (sure) => { void approve(sure); },
    newSession: clearScreen,
    dispose: () => {
      turn++;
      drop();
      draft = null;
      geoTurn++;
      clearTimeout(geoTimer);
      for (const kept of [left, lists, agents, geos, versions, seen, diffs]) kept.clear();
      live.dispose();
    },
    load,
    loadAgain,
    expectSite: (id) => { if (get().warm !== id) set({ warm: id }); },
    expectRequest: (id) => { void expectRequest(id); },
    openSite,
    openRequest,
    connectSite,
    removeSite,
    planRestore: (to) => client.planRestore(get().siteId as string, to),
    startRestore,
    recheck: () => { void recheck(); },
    updateDraft,
    checkFit,
    pickModel: (provider, model) => {
      const { catalogue, choice } = get();
      // Another provider's levels mean something else, so it starts with its usual one.
      choose(choiceOf(catalogue, provider, model, provider === choice.provider ? choice.effort : undefined));
    },
    pickEffort: (effort) => choose({ ...get().choice, effort }),
    askAgent,
    askGeo,
    checkGeo: () => changeGeo(client.checkGeo),
    startAudit: async (customers, olostep) => {
      await changeGeo((siteId) => client.startAudit(siteId, { ...customers, olostep }, auditor(get())));
      // The chat tells how it goes. The draft on screen stays in the history, and what is typed stays in the field.
      const { draft: typed } = get();
      clearScreen();
      set({ draft: typed, geoPicked: null });
    },
    stopAudit: () => changeGeo(client.stopAudit),
    retryAudit: () => changeGeo(client.retryAudit),
    sayOlostep: () => changeGeo(client.sayOlostep),
    saveQuestions: (questions) => changeGeo((siteId) => client.saveQuestions(siteId, questions)),
    confirmNames: (names) => changeGeo((siteId) => client.confirmNames(siteId, names)),
    checkAnswers: (credits) => changeGeo((siteId) => client.checkAnswers(siteId, credits)),
    retryAnswers: (credits) => changeGeo((siteId) => client.retryAnswers(siteId, credits)),
    stopAnswers: () => changeGeo(client.stopAnswers),
    getAnswers: () => client.getAnswers(get().siteId ?? ''),
    answerFinding: (id, answers) => changeGeo((siteId) => client.answerFinding(siteId, id, answers)),
    hideFinding: (id, hidden) => changeGeo((siteId) => client.hideFinding(siteId, id, hidden)),
    fixFindings,
    runAgain: () => { const { request, fixing } = get(); if (request) submit(request.text, fixing); },
    tick: () => {
      const { requests, openId } = get();
      if (!requests.some((r) => r.id !== openId && !FINISHED.has(r.status))) return;
      void refresh();
      const { geo } = get();
      if ([...(geo?.scan?.findings ?? []), ...(geo?.review?.findings ?? [])].some((f) => f.state !== 'open')) void askGeo();
    },
  };
}
