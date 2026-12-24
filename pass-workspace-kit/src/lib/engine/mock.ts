// The scripted engine (NEXT_PUBLIC_ENGINE=mock): the prototype's Café Linde flow with its texts and
// delays, played through the live engine's ingest, so the screen works exactly as with the API.
import { createLiveEngine, type StoreApi } from './live';
import {
  CHECK_RESULTS, diffs, plan, question, suggest, tweakFor, understand,
  type DiffKey, type PatchKey, type Tweak,
} from './mock-data';
import { useMockSite } from './mock-site';
import type { Card, DiffHunk, Engine, Option, Step } from './types';

const site = useMockSite;

/** Label, Sunday hours and diffs follow the tweaks of what is live plus, in a draft, what is in review. */
function hunkFor(key: DiffKey | null, T: Tweak): DiffHunk | null {
  if (!key) return null;
  const bookLabel = T.reserve ? 'Reserve a table' : 'Book a table';
  const sunday = T.brunch ? '9:00–18:00 · brunch till 14:00' : '9:00–18:00';
  const [file, stats, lines] = diffs(T, site.getState().href, bookLabel, sunday)[key];
  return { file, stats, lines };
}

export function createMockEngine(store: StoreApi): Engine {
  const { get, set } = store;
  const live = createLiveEngine(store);
  let timers: ReturnType<typeof setTimeout>[] = [];
  const clear = () => { timers.forEach(clearTimeout); timers = []; };
  const later = (ms: number, fn: () => void) => { timers.push(setTimeout(fn, ms)); };

  const mine = (): Card[] => { const s = get(); const r = s.request; return r ? s.cards.filter((c) => c.reqId === r.id) : []; };
  const emit = (src: string, text: string, lvl?: 'info' | 'warn') => live.ingest({ type: 'log', src, text, lvl });

  /** Cards from the plan, remembered with the part of the page they change. */
  function addPlan(text: string, tasks: { title: string; file: string; agent: string; queue: Step[]; patch: PatchKey | null; diff: DiffKey | null; tweak: Tweak }[], revision: boolean) {
    const first = get().next;
    site.setState((m) => {
      const cards = { ...m.cards };
      tasks.forEach((t, i) => { cards[first + i] = { patch: t.patch, tweak: t.tweak }; });
      return { cards };
    });
    live.ingest({
      type: 'plan', text, revision,
      tasks: tasks.map((t) => ({ title: t.title, file: t.file, agent: t.agent, queue: t.queue, diffHunk: hunkFor(t.diff, t.tweak) })),
    });
    return tasks.map((_, i) => first + i);
  }

  function split(text: string) {
    const steps = plan(text);
    const n = steps.length;
    const ids = addPlan(
      n > 1 ? 'I split it into ' + n + ' tasks. Each agent takes one, at the same time, on a draft branch.' : 'One task, on a draft branch:',
      steps.map((p, i) => ({ title: p.title, file: p.file, agent: 'agent-' + (i + 1), queue: p.lines, patch: p.patch, diff: p.diff, tweak: {} })),
      false,
    );
    later(500, () => runAll(ids, text));
  }

  function runAll(ids: number[], text: string) {
    let left = ids.length;
    ids.forEach((id, i) => later(i * 450, () => runOne(id, () => { left -= 1; if (left === 0) finish(text); })));
  }

  function runOne(id: number, done: () => void) {
    const c0 = get().cards.find((c) => c.id === id);
    if (!c0) return;
    live.ingest({ type: 'task.start', cardId: id });
    c0.queue.forEach((step, k) => later(800 * (k + 1), () => live.ingest({ type: 'task.step', cardId: id, step })));
    later(800 * c0.queue.length + 500, () => {
      live.ingest({ type: 'task.done', cardId: id });
      emit('build', 'Draft rebuilt · draft--cafe-linde.pass.app · 0.' + (2 + (id % 3)) + 's');
      later(250, done);
    });
  }

  function finish(text: string) {
    const cards = mine().filter((c) => c.status === 'review');
    const warns = cards.flatMap((c) => c.log.filter((st) => st.type === 'warn').map((st) => c.agent + ' · ' + st.text));
    emit('checks', 'Accessibility AA · 7.4:1');
    emit('checks', 'Mobile layout · 390 px ok');
    emit('checks', 'Performance · Lighthouse 98');
    live.ingest({ type: 'checks', items: CHECK_RESULTS.map(([name, detail]) => ({ name, detail, status: 'run' })) });
    live.ingest({ type: 'draft.ready', warns, chips: suggest(text) });
  }

  function start(text: string) {
    const lines = understand(text);
    emit('pass', 'Reading cafe-linde.at · index.html, styles.css');
    lines.forEach((_, i) => later(300 + i * 380, () => live.ingest({ type: 'think.progress', lines: lines.slice(0, i + 1) })));
    later(1500, () => {
      live.ingest({ type: 'think.done', lines });
      const qn = question(text);
      if (qn) live.ingest({ type: 'ask', ...qn });
      else split(text);
    });
  }

  function answered(opt: Option) {
    site.setState({ href: opt.href || (/mail/i.test(opt.label) ? 'mailto:hallo@cafe-linde.at' : '#book') });
    const r = get().request;
    if (r) later(600, () => split(r.text));
  }

  function revise(text: string) {
    const old = mine().filter((c) => c.status === 'review');
    if (!old.length) return;
    const extra = tweakFor(text);
    const queue: Step[] = [
      { type: 'read', text: 'Read the draft · ' + old[0].file },
      { type: 'edit', text: 'Apply “' + (text.length > 34 ? text.slice(0, 32) + '…' : text) + '”' },
      { type: 'run', text: 'Build ok · 0.2s' },
    ];
    // The updated cards replace the old draft's cards.
    const ids = old.map((c) => c.id);
    set((s) => ({ cards: s.cards.map((c) => (ids.includes(c.id) ? { ...c, status: 'discarded' as const } : c)) }));
    later(600, () => {
      const known = site.getState().cards;
      const made = addPlan(
        old.length > 1 ? 'Got it. Both agents update their part of the draft:' : 'Got it. Updating the draft:',
        old.map((c) => {
          const prev = known[c.id] || { patch: null, tweak: {} };
          return { title: c.title, file: c.file, agent: c.agent, queue, patch: prev.patch, diff: prev.patch, tweak: { ...prev.tweak, ...extra } };
        }),
        true,
      );
      later(300, () => runAll(made, get().request?.text || text));
    });
  }

  /** Shipping takes a moment here too. A reload in between leaves the draft in review. */
  function approve(sure = false) {
    const s = get();
    if (!s.ready || s.shipping || !mine().some((c) => c.status === 'review')) return;
    if (s.fit?.changed && !sure) { set({ sure: true }); return; }
    live.ingest({ type: 'ship.start' });
    later(1600, () => {
      emit('build', 'Production build');
      live.ingest({ type: 'deployed', v: get().version + 1 });
    });
  }

  function submit(text: string) {
    const before = get();
    live.submit(text);
    const after = get();
    if (after.request && after.request !== before.request) start(after.request.text);
    else if (before.awaiting && !after.awaiting) answered({ key: 'custom', label: text.trim(), sub: '' });
    else if (before.ready && !after.ready && after.splitting) revise(text);
  }

  return {
    ...live,
    submit,
    approve,
    revise: (text) => submit(text),
    answer: (opt) => {
      if (typeof opt === 'string') return submit(opt);
      const waiting = get().awaiting;
      live.answer(opt);
      if (waiting && !get().awaiting) answered(opt);
    },
    stop: () => { clear(); live.stop(); },
    dispose: () => { clear(); if (get().shipping) set({ shipping: false }); live.dispose(); },
  };
}
