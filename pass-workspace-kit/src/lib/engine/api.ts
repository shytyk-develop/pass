// The real engine (NEXT_PUBLIC_ENGINE=api): the live engine fed by the Pass API (backend/).
// A request is sent with POST /requests; GET /requests/{id} is then polled every second and every
// new backend event becomes what the screen shows: thinking lines, the plan, agent steps, Logs.
// Statuses drive the states: working → a plan with agent-1, review → Draft ready with the preview
// and the files from GET /requests/{id}/changes. Approving sends POST /requests/{id}/approve and
// polls on until the merge is live in production.
// Static for now in this mode: questions from Pass, a second agent, the checks, rollback.
import { client, ApiError, type ApiEvent, type ApiFileChange, type ApiRequest } from './client';
import { createLiveEngine, unfinished, type StoreApi } from './live';
import type { DiffHunk, DiffSign, Engine, LogLevel, Step, StepType } from './types';

const POLL_MS = 1000;
/** After a page reload, polls that bring nothing new are spaced out up to this. */
const MAX_POLL_MS = 10_000;
/** Consecutive failed polls before the request is reported as lost. */
const MAX_POLL_ERRORS = 5;
const FINISHED = new Set(['review', 'live', 'failed', 'stopped']);
/** Lines of one file's diff shown in the Changes tab. */
const MAX_DIFF_LINES = 400;

/** Backend events the chat already says in its own words. */
const SILENT = /^New request · /;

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
  /** Picked up after a page reload: polls back off while nothing new arrives. */
  resumed: boolean;
  delay: number;
};

/** The part of a job kept in the store across a page reload. */
export type SavedJob = Omit<Job, 'seen' | 'errors' | 'resumed' | 'delay'> & { seen: string[] };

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

export function createApiEngine(store: StoreApi): Engine {
  const { get, set } = store;
  const live = createLiveEngine(store);
  let job: Job | null = null;
  /** The finished job whose draft is under review: what Approve ships. */
  let draft: Job | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  /** Forget the running job. Polls still in flight see a different job and drop their result. */
  const drop = () => {
    job = null;
    if (timer) { clearTimeout(timer); timer = null; }
  };

  /** Keep the followed request, or the draft under review, in the store for a reload. */
  const save = () => {
    const j = job ?? draft;
    set({
      job: j && {
        id: j.id, text: j.text, revision: j.revision, seen: [...j.seen], thoughts: j.thoughts, cardId: j.cardId,
        file: j.file, edited: j.edited, noChanges: j.noChanges, shipping: j.shipping,
      },
    });
  };

  const fail = (j: Job, text: string) => {
    if (job !== j) return;
    drop();
    if (j.shipping) {
      // The backend carries on without us, and approving twice is safe.
      live.ingest({ type: 'ship.failed', text: text.replace(/\.?$/, '.') + ' The deploy may still be running. Approve again to check on it.' });
      save();
      return;
    }
    live.ingest({ type: 'failed', text });
    save();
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
    const err = [...r.events].sort((a, b) => a.ts.localeCompare(b.ts)).reverse().find((e) => e.level === 'error');
    const why = (err ? err.text : 'the request is ' + r.status).replace(/\.?$/, '.');
    live.ingest({
      type: 'ship.failed',
      text: r.status === 'failed'
        ? 'The draft is merged, but the live site is not updated yet: ' + why + ' Approve again to re-check the deploy.'
        : 'Couldn’t ship the draft: ' + why + ' Nothing changed on the live site.',
    });
  }

  function finish(j: Job, r: ApiRequest) {
    drop();
    if (j.shipping) { shipped(r); return; }
    if (r.status === 'failed' || r.status === 'stopped') {
      const err = [...r.events].reverse().find((e) => e.level === 'error');
      live.ingest({ type: 'failed', text: err ? err.text : 'The request was ' + r.status });
      return;
    }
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
      live.ingest({ type: 'log', src: 'pass', text: 'Could not load changes · ' + (err instanceof Error ? err.message : String(err)), lvl: 'warn' });
      return;
    }
    if (!files.length) return;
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
      for (const e of [...r.events].sort((a, b) => a.ts.localeCompare(b.ts))) {
        if (j.seen.has(e.id)) continue;
        j.seen.add(e.id);
        apply(j, r, e);
      }
      if (j.cardId == null && r.status !== 'thinking' && !FINISHED.has(r.status)) plan(j, r);
      const news = j.seen.size > before || j.cardId !== card;
      if (FINISHED.has(r.status)) { finish(j, r); save(); return; }
      if (news) { j.delay = POLL_MS; save(); } else slower(j);
      poll(j);
    }, j.delay);
  }

  function slower(j: Job) {
    if (j.resumed) j.delay = Math.min(j.delay * 2, MAX_POLL_MS);
  }

  /** After a page reload: follow the last request again, or put its draft back up for approval. */
  function resume() {
    const s = get();
    if (job || draft) return;
    const saved = s.job;
    const restore = (shipping: boolean): Job => ({ ...(saved as SavedJob), seen: new Set(saved?.seen), shipping, errors: 0, resumed: true, delay: POLL_MS });
    if (saved?.id && s.ready) {
      draft = restore(false);
      const c = s.cards.find((x) => x.id === saved.cardId);
      if (c && !c.diffHunks && !saved.noChanges) void changes(saved.id, c.id); // the reload cut it off
    }
    if (saved?.id && (saved.shipping || unfinished(s))) {
      job = restore(saved.shipping);
      set({ shipping: saved.shipping, splitting: !saved.shipping && saved.revision && saved.cardId == null });
      poll(job);
    } else if (unfinished(s)) {
      live.ingest({ type: 'failed', text: 'the page was reloaded before the Pass API accepted the request' });
      save();
    }
  }

  async function approve() {
    const s = get();
    if (!draft || !s.ready || s.shipping) return;
    const j: Job = { ...draft, errors: 0, shipping: true, resumed: false, delay: POLL_MS };
    drop();
    job = j;
    live.ingest({ type: 'ship.start' });
    save();
    try {
      await client.approveRequest(j.id as string);
      if (job === j) poll(j);
    } catch (err) {
      if (job !== j) return;
      drop();
      live.ingest({ type: 'ship.failed', text: 'Couldn’t approve the draft: ' + (err instanceof Error ? err.message : String(err)).replace(/\.?$/, '.') });
      save();
    }
  }

  async function start(text: string, revision: boolean) {
    drop();
    draft = null;
    const j: Job = { text, revision, id: null, seen: new Set(), thoughts: [], cardId: null, file: 'app/page.tsx', edited: false, noChanges: false, errors: 0, shipping: false, resumed: false, delay: POLL_MS };
    job = j;
    save();
    try {
      const r = await client.createRequest(text);
      if (job !== j) return;
      j.id = r.id;
      save();
      poll(j);
    } catch (err) {
      fail(j, err instanceof ApiError ? err.message : String(err));
    }
  }

  function submit(text: string) {
    const before = get();
    live.submit(text);
    const after = get();
    if (after.request && after.request !== before.request) {
      void start(after.request.text, false);
    } else if (before.ready && !after.ready && after.splitting && after.request) {
      // A change to a draft under review. Each backend request starts from main, so it gets the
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
      save();
    },
    approve: () => { void approve(); },
    newSession: () => {
      live.newSession();
      if (!get().request) { drop(); draft = null; save(); }
    },
    resume,
    dispose: () => { drop(); draft = null; live.dispose(); },
  };
}
