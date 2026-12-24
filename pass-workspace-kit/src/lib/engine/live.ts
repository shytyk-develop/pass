import { HOLD_MS } from '../action';
import { agentName } from '../models';
import { me } from '../session';
import { idleChecks } from './data';
import type {
  Action, Card, Deployment, Engine, EngineEvent, LogLevel, LogMeta, Message, MessageBody, MessageOf, Option, Range, Request, WorkspaceState,
} from './types';

export type StoreApi = {
  get: () => WorkspaceState;
  set: (partial: Partial<WorkspaceState> | ((s: WorkspaceState) => Partial<WorkspaceState>)) => void;
};

/** The last request was still being worked on: no draft, question, deploy or stop has ended it. */
export function unfinished(s: WorkspaceState) {
  const r = s.request;
  if (!r || s.ready || s.awaiting || s.stopped) return false;
  return !s.cards.some((c) => c.reqId === r.id && (c.status === 'live' || c.status === 'reverted'));
}

/** `clock` gives the time of what happens; the api engine sets it back to replay a past request. */
export function createLiveEngine({ get, set }: StoreApi, clock: () => number = Date.now): Engine {
  let toastTimer: ReturnType<typeof setTimeout> | null = null;
  const clearToastTimer = () => { if (toastTimer) { clearTimeout(toastTimer); toastTimer = null; } };

  const upd = (id: number, fn: (c: Card) => Card) => set((s) => ({ cards: s.cards.map((c) => (c.id === id ? fn({ ...c }) : c)) }));
  const card = (id: number) => get().cards.find((c) => c.id === id);
  const mine = () => { const s = get(); const r = s.request; return r ? s.cards.filter((c) => c.reqId === r.id) : []; };

  const say = (body: MessageBody): number => {
    let id = 0;
    set((s) => { id = s.mc + 1; return { mc: id, messages: s.messages.concat({ id, t: clock(), ...body } as Message) }; });
    return id;
  };
  const author = () => { const p = me(); return { who: p.who, initials: p.initials, avatar: p.avatar }; };
  const patch = <K extends Message['kind']>(id: number, kind: K, fn: (m: MessageOf<K>) => MessageOf<K>) =>
    set((s) => ({ messages: s.messages.map((m) => (m.id === id && m.kind === kind ? fn({ ...(m as MessageOf<K>) }) : m)) }));
  const msg = <K extends Message['kind']>(id: number | null, kind: K) =>
    get().messages.find((m) => m.id === id && m.kind === kind) as MessageOf<K> | undefined;
  const lastThink = () => {
    const list = get().messages.filter((m) => m.kind === 'think') as MessageOf<'think'>[];
    return list[list.length - 1];
  };
  const lastPlan = () => {
    const list = get().messages.filter((m) => m.kind === 'plan') as MessageOf<'plan'>[];
    return list[list.length - 1];
  };

  const emit = (src: string, text: string, meta?: LogMeta | null, lvl?: LogLevel) =>
    set((s) => { const id = s.lid + 1; return { lid: id, logs: s.logs.concat({ id, t: clock(), src, text, lvl: lvl || 'info', ...(meta || {}) }) }; });
  const group = (text: string) =>
    set((s) => { const id = s.lid + 1; return { lid: id, logs: s.logs.concat({ id, t: clock(), group: true, text }) }; });
  const rmeta = (req?: Request | null): LogMeta => {
    const r = req || get().request;
    return r ? { reqLabel: 'Request #' + r.id + ' · “' + r.text + '”', branch: 'draft/req-' + r.id } : {};
  };

  const busy = () => {
    const s = get();
    return s.shipping || s.splitting || s.cards.some((c) => c.status === 'working' || c.status === 'todo')
      || (!s.ready && mine().some((c) => c.status === 'review'))
      || s.messages.some((m) => m.kind === 'think' && !m.done);
  };
  const reviewing = () => get().ready && mine().some((c) => c.status === 'review');

  const toast = (text: string) => {
    const tag = clock();
    set({ toast: { text, tag } });
    clearToastTimer();
    toastTimer = setTimeout(() => { const t = get().toast; if (t && t.tag === tag) set({ toast: null }); }, 3200);
  };

  let shipTimer: ReturnType<typeof setTimeout> | undefined;
  /** The result of shipping, on the Approve buttons for a moment. */
  const shipEnded = (ship: 'done' | 'failed') => {
    clearTimeout(shipTimer);
    set({ ship });
    shipTimer = setTimeout(() => { if (get().ship === ship) set({ ship: 'idle' }); }, HOLD_MS[ship]);
  };

  const closeThink = () => {
    const th = lastThink();
    if (th && !th.done) {
      patch(th.id, 'think', (m) => ({ ...m, done: true, shown: m.lines.length, dur: (clock() - m.t) / 1000 }));
    }
  };

  function submit(raw: string) {
    const text = (raw || '').trim();
    if (!text) return;
    if (get().awaiting) return answerAsk({ key: 'custom', label: text, sub: '' }, true);
    if (busy()) return;
    if (reviewing()) return revise(text);
    const s = get();
    const reqId = s.reqId + 1;
    const req: Request = { id: reqId, text };
    set({
      history: [req].concat(s.history), reqId, request: req, splitting: false, shipping: false, ship: 'idle', ready: false, stopped: false, restore: null, fit: null, sure: false,
      draft: '', mode: 'live', checks: idleChecks().map((c, i) => ({ ...c, status: i === 0 ? 'run' : 'wait', detail: i === 0 ? 'running…' : 'waiting' })),
    });
    say({ kind: 'person', ...author(), text });
    say({ kind: 'think', reqId, done: false, lines: [], shown: 0 });
    const rm = rmeta(req);
    group('Request #' + reqId + ' · ' + text);
    emit('pass', 'New request from ' + me().short + ' · “' + text + '”', rm);
    emit('pass', 'Reading ' + s.siteHost, rm);
  }

  function answerAsk(opt: Option, typed: boolean) {
    const askId = get().awaiting;
    const m = msg(askId, 'ask');
    if (!m || m.answer || get().awaiting !== askId) return;
    const r = get().request as Request;
    patch(m.id, 'ask', (x) => ({ ...x, answer: opt.label }));
    if (typed) say({ kind: 'person', ...author(), text: opt.label });
    set({ awaiting: null, splitting: true, draft: '' });
    emit('review', me().short + ' answered · ' + opt.label, rmeta());
    void r;
  }

  function revise(text: string) {
    const r = get().request as Request;
    set({ draft: '', mode: 'live', ready: false, splitting: true, ship: 'idle', fit: null, sure: false, checks: idleChecks().map((c, i) => ({ ...c, status: i === 0 ? 'run' : 'wait', detail: i === 0 ? 'running…' : 'waiting' })) });
    say({ kind: 'person', ...author(), text });
    group('Revision · ' + text);
    emit('review', me().short + ' asked for changes · “' + text + '”', rmeta());
    void r;
  }

  function approve() {
    if (!reviewing()) return;
    const v = get().version + 1;
    ingest({ type: 'ship.start' });
    emit('build', 'Production build', rmeta());
    ingest({ type: 'deployed', v });
  }

  /** The draft under review is in production as version v. */
  function shipped(v: number, title?: string, who?: string) {
    const ids = mine().filter((c) => c.status === 'review').map((c) => c.id);
    const s = get();
    const host = s.siteHost;
    const res = s.messages.filter((m) => m.kind === 'result' && m.reqId === s.request?.id).pop();
    if (res) patch(res.id, 'result', (m) => ({ ...m, shipped: v }));
    const at = clock();
    set((st) => ({
      cards: st.cards.map((c) => (ids.includes(c.id) ? { ...c, status: 'live' as const, ver: v } : c)),
      version: v, mode: 'live', ready: false, shipping: false, previewUrl: null,
      deployments: [{ v, title: title || (st.request ? st.request.text : 'Update'), who: who || me().short, at } satisfies Deployment, ...st.deployments],
      now: at,
    }));
    emit('deploy', 'Deployed v' + v + ' to ' + host, rmeta());
    say({ kind: 'deploy', text: 'Deployed v' + v + ' to ' + host, status: 'Deployed', ver: 'v' + v, detail: host, who: who || me().short });
    toast('v' + v + ' is live on ' + host);
    shipEnded('done');
  }

  /** Ends the running work: closes thinking and open plan ranges, stops unfinished cards, says why.
   *  With `keepDraft` the draft from before this work goes back to review. */
  function halt(text: string, { href, keepDraft = false, actions }: { href?: string; keepDraft?: boolean; /** Nothing went wrong: these take the place of “Run again”. */ actions?: Action[] } = {}) {
    const calm = !!actions;
    const now = clock();
    set((s) => ({
      messages: s.messages.map((m) => {
        if (m.kind === 'think' && !m.done) return { ...m, done: true, shown: m.lines.length, dur: (now - m.t) / 1000 };
        if (m.kind === 'plan') {
          const range: Record<number, Range> = {};
          Object.keys(m.range).map(Number).forEach((id) => {
            const rg = m.range[id];
            const c = s.cards.find((x) => x.id === id);
            range[id] = rg.from != null && rg.to == null ? { ...rg, to: c ? c.log.length : rg.from, t1: now, ...(calm ? {} : { stopped: true as const }) } : rg.to == null ? { ...rg, stopped: true } : rg;
          });
          return { ...m, range };
        }
        return m;
      }),
    }));
    const ids = mine().filter((c) => c.status === 'todo' || c.status === 'working' || (c.status === 'review' && !keepDraft)).map((c) => c.id);
    set((s) => ({
      cards: s.cards.map((c) => (ids.includes(c.id) ? { ...c, status: calm ? 'unchanged' as const : 'stopped' as const } : c)),
      splitting: false, shipping: false, ready: keepDraft, stopped: !keepDraft, toast: null, mode: keepDraft ? 'draft' : 'live', awaiting: null,
      checks: idleChecks(),
    }));
    say({ kind: 'text', text, href, actions, chips: keepDraft || calm ? undefined : ['Run again'] });
  }

  function stop() {
    if (!busy() || get().shipping) return; // an approved draft may already be merged
    halt('Stopped. Nothing changed on the live site, and the unfinished draft was thrown away.');
    emit('pass', 'Stopped by ' + me().short + ' · live site unchanged', rmeta(), 'warn');
  }

  function newSession() {
    if (busy() || get().awaiting) return;
    const ids = mine().filter((c) => c.status === 'review').map((c) => c.id);
    set((s) => ({
      messages: [], cards: s.cards.map((c) => (ids.includes(c.id) ? { ...c, status: 'discarded' as const } : c)),
      request: null, restore: null, fit: null, sure: false, ready: false, stopped: false, shipping: false, ship: 'idle', splitting: false, draft: '', mode: 'live', previewUrl: null,
      checks: idleChecks(),
    }));
  }

  /** The demo's versions whose changes are on the site in version `v`. */
  function changesIn(v: number): number[] {
    const same = get().deployments.find((x) => x.v === v)?.same;
    return v < 1 ? [] : same !== undefined ? changesIn(same) : [...changesIn(v - 1), v];
  }

  /** The demo goes back to a version at once. 0: the site before Pass. */
  function rollback(target: number) {
    if (busy() || target >= get().version) return;
    const v = get().version + 1;
    const at = clock();
    const host = get().siteHost;
    const name = target ? 'v' + target : 'before Pass';
    const there = changesIn(target);
    set((s) => ({
      now: at,
      cards: s.cards.map((c) => (c.status === 'live' || c.status === 'reverted' ? { ...c, status: there.includes(c.ver || 0) ? 'live' as const : 'reverted' as const } : c)),
      deployments: [{ v, title: 'Back to ' + name, who: me().short, at, same: target } satisfies Deployment, ...s.deployments],
      version: v, mode: 'live', previewUrl: null, sure: false,
      fit: s.ready ? { changed: true, conflict: false, head: '' } : null,
    }));
    group('Back to ' + name);
    emit('deploy', 'Going back to ' + name + ' · asked by ' + me().short);
    emit('deploy', 'Deployed v' + v + ' (same files as ' + (target ? name : 'before Pass') + ') to ' + host);
    say({ kind: 'deploy', text: 'Back to ' + name + ' · deployed as v' + v, status: 'Deployed', ver: 'v' + v, detail: 'back to ' + name + ' · ' + host, who: me().short });
    toast('v' + v + ' is live · back to ' + name);
  }

  function ingest(event: EngineEvent) {
    const s = get();
    const rm = rmeta();
    switch (event.type) {
      case 'think.progress': {
        const th = lastThink();
        if (!th || th.done) return;
        patch(th.id, 'think', (m) => ({ ...m, lines: event.lines, shown: event.lines.length }));
        return;
      }
      case 'think.done': {
        const th = lastThink();
        if (!th || th.done) return;
        const lines = event.lines ?? th.lines;
        patch(th.id, 'think', (m) => ({ ...m, lines, shown: lines.length, done: true, dur: (clock() - m.t) / 1000 }));
        set({ splitting: false });
        return;
      }
      case 'ask': {
        const th = lastThink();
        if (th && !th.done) closeThink();
        const r = s.request;
        if (!r) return;
        const askId = say({ kind: 'ask', reqId: r.id, q: event.q, sub: event.sub, options: event.options, answer: null });
        emit('pass', 'Asked the team · ' + event.q, rm);
        set({ splitting: false, awaiting: askId, checks: idleChecks() });
        return;
      }
      case 'plan': {
        closeThink();
        const r = s.request;
        if (!r) return;
        let next = get().next;
        const made: Card[] = event.tasks.map((p) => ({
          id: next++, title: p.title, file: p.file, status: 'todo', agent: p.agent,
          log: [], queue: p.queue || [], reqId: r.id, diffHunk: p.diffHunk ?? null,
        }));
        const range: Record<number, Range> = {};
        made.forEach((c) => { range[c.id] = { from: null, to: null }; });
        set((st) => ({ cards: st.cards.concat(made), next, splitting: false, awaiting: null }));
        emit('pass', 'Split into ' + made.length + (made.length > 1 ? ' tasks' : ' task') + ' · branch draft/req-' + r.id + (made.length > 1 ? ' · running in parallel' : ''), rm);
        made.forEach((c) => emit('pass', c.agent + ' ← ' + c.title, { ...rm, task: c.title, file: c.file }));
        say({ kind: 'plan', reqId: r.id, range, revision: event.revision, text: event.text, by: event.by });
        return;
      }
      case 'plan.link': {
        const plan = lastPlan();
        if (plan) patch(plan.id, 'plan', (m) => ({ ...m, href: event.href }));
        return;
      }
      case 'task.start': {
        const c0 = card(event.cardId);
        const plan = lastPlan();
        if (!c0 || !plan) return;
        const started = clock();
        upd(event.cardId, (c) => ({ ...c, status: 'working' }));
        patch(plan.id, 'plan', (m) => ({ ...m, range: { ...m.range, [event.cardId]: { from: c0.log.length, to: null, t0: started, t1: null, pace: event.pace } } }));
        emit(c0.agent, 'Started · ' + (c0.file ? c0.file + ' on ' : '') + (rm.branch || 'draft'), { ...rm, task: c0.title, file: c0.file });
        return;
      }
      case 'task.step': {
        const c0 = card(event.cardId);
        if (!c0) return;
        upd(event.cardId, (c) => ({ ...c, log: c.log.concat({ ...event.step, t: clock() }), queue: c.queue.length ? c.queue : c.queue.concat(event.step) }));
        emit(c0.agent, event.step.text, { ...rm, task: c0.title, file: c0.file }, event.step.type === 'warn' ? 'warn' : 'info');
        return;
      }
      case 'task.done': {
        const c0 = card(event.cardId);
        const plan = lastPlan();
        if (!c0 || !plan) return;
        const len = c0.log.length;
        upd(event.cardId, (c) => ({ ...c, status: 'review' }));
        patch(plan.id, 'plan', (m) => {
          const rg = m.range[event.cardId] || { from: 0, to: null };
          return { ...m, range: { ...m.range, [event.cardId]: { ...rg, to: len, t1: clock() } } };
        });
        emit(c0.agent, 'Done · ' + (rm.branch || 'draft'), { ...rm, task: c0.title, file: c0.file });
        return;
      }
      case 'draft.ready': {
        const plan = lastPlan();
        const r = s.request;
        if (!plan || !r) return;
        const t0 = Object.values(plan.range).map((rg) => rg.t0).filter((n): n is number => n != null);
        const start = t0.length ? Math.min(...t0) : plan.t;
        emit('pass', (plan.revision ? 'Draft updated' : 'Draft ready') + ' waiting for review', rm);
        say({
          kind: 'result', reqId: r.id, planId: plan.id, revision: !!plan.revision,
          dur: (clock() - start) / 1000, warns: event.warns || [], shipped: null,
          chips: event.chips, checkLabel: event.checkLabel, checkDetail: event.checkDetail, by: event.by,
        });
        set({
          mode: 'draft', ready: true, splitting: false, shipping: false,
          previewUrl: event.previewUrl === undefined ? s.previewUrl : event.previewUrl,
          checks: get().checks.map((c) => (
            c.status === 'run' || c.status === 'wait'
              ? { ...c, status: 'pass' as const, detail: c.detail === 'running…' || c.detail === 'waiting' || c.detail === '—' ? 'ok' : c.detail }
              : c
          )),
        });
        return;
      }
      case 'log':
        emit(event.src, event.text, event.meta, event.lvl);
        return;
      case 'log.group':
        group(event.text);
        return;
      case 'checks':
        set({ checks: event.items });
        return;
      case 'preview':
        set({
          previewUrl: event.previewUrl === undefined ? s.previewUrl : event.previewUrl,
          prodUrl: event.prodUrl === undefined ? s.prodUrl : event.prodUrl,
        });
        return;
      case 'failed':
        if (!s.request) return;
        halt(
          (event.keepDraft ? 'Couldn’t change the draft: ' : 'Couldn’t finish: ') + event.text.replace(/\.?$/, '.')
            + (event.keepDraft ? ' The previous draft is still here.' : ' Nothing changed on the live site.'),
          event,
        );
        return;
      case 'stopped':
        if (!s.request) return;
        halt('Stopped. ' + (event.keepDraft ? 'The previous draft is still here.' : 'Nothing changed on the live site.'), event);
        return;
      case 'unchanged':
        if (!s.request) return;
        halt(event.keepDraft ? 'Nothing changed. The draft is as it was.' : 'Nothing changed. ' + agentName(s.catalogue, s.worker) + ' looked at the site and left it as it is.', event);
        return;
      case 'note':
        say({ kind: 'text', text: event.text });
        return;
      case 'ship.start':
        set({ shipping: true, ship: 'busy', sure: false });
        group('Deploy v' + (s.version + 1));
        emit('deploy', 'Approved by ' + me().short + ' · promoting ' + (rm.branch || 'draft') + ' to production', rm);
        return;
      case 'ship.failed':
        set({ shipping: false });
        shipEnded('failed');
        say({ kind: 'text', text: event.text, actions: event.actions });
        return;
      case 'restore.start': {
        const reqId = s.reqId + 1;
        const request: Request = { id: reqId, text: event.text };
        set({ history: [request].concat(s.history), reqId, request, restore: { name: event.name }, ready: false, stopped: false, mode: 'live', fit: null, sure: false });
        say({ kind: 'person', ...author(), text: event.text });
        say({ kind: 'text', text: 'The site gets the files ' + (event.name === 'before Pass' ? 'from ' : 'of ') + event.name + ' again, as a new version. The other versions are kept.' });
        group(event.text);
        set({ shipping: true, ship: 'busy' });
        return;
      }
      case 'restore.failed':
        set((st) => ({ shipping: false, ship: 'idle', phase: 'failed', restore: st.restore && { ...st.restore, error: event.text } }));
        say({ kind: 'text', text: event.text, actions: event.actions });
        return;
      case 'deployed':
        shipped(event.v, event.title, event.who);
        return;
    }
  }

  return {
    submit,
    answer: (opt) => (typeof opt === 'string' ? submit(opt) : answerAsk(opt, false)),
    revise,
    approve,
    stop,
    newSession,
    rollback,
    ingest,
    // Nothing outside the page carries the work on, so it ended with the reload.
    resume: () => { if (unfinished(get())) ingest({ type: 'failed', text: 'the page was reloaded while Pass was working' }); },
    dispose: () => { clearToastTimer(); clearTimeout(shipTimer); set({ ship: 'idle' }); },
  };
}
