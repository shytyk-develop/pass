// Thread part of renderVals(): messages, status chip, title.
import type { ActionStatus } from '../action';
import { auditing } from '../audit';
import { ENGINE } from '../config';
import { isScripted, SRC_COLOR } from '../engine/data';
import type { Action, Card, CardStatus, Message, MessageOf, Option, Stage, StepType, WorkspaceState } from '../engine/types';
import { hm, plural } from '../format';
import { me } from '../session';
import { runningTrack, trackOf, type Track } from './activity';
import { workerName, type Derived } from './derive';

const PASS_KINDS = ['think', 'ask', 'plan', 'result', 'text'];
const isPassKind = (m: Message | undefined) => !!m && PASS_KINDS.includes(m.kind);

const STATE: Record<CardStatus, [string, string, string]> = { unchanged: ['No changes', 'var(--muted)', 'var(--muted)'], discarded: ['Discarded', 'var(--muted)', 'var(--muted)'], todo: ['Queued', 'var(--muted)', 'var(--muted)'], working: ['', 'var(--accent-text)', 'var(--text)'], review: ['In draft', 'var(--accent-text)', 'var(--text)'], live: ['Live', 'var(--ok)', 'var(--muted)'], reverted: ['Reverted', 'var(--muted)', 'var(--muted)'], stopped: ['Stopped', 'var(--muted)', 'var(--muted)'] };

export type StepVM = { running: boolean; type: StepType | null; text: string; color: string; starts?: Stage };

export type TaskVM = {
  key: string; agent: string; agentColor: string; title: string; sep: string; status: CardStatus;
  state: string; stateColor: string; titleColor: string; bg: string; meta: string; stats: string; hasStats: boolean;
  open: boolean; openRaw: boolean; chev: string; steps: StepVM[]; /** The run, for what goes on between the steps. */ track?: Track; hasLog: boolean; logLabel: string;
};

export type ThinkVM = { key: string; /** The agent that Pass starts. */ who: string; thinking: boolean; thought: boolean; dur: string; open: boolean; openRaw: boolean; chev: string; lines: string[]; /** Real work of Pass goes on since then. */ since?: number };
export type AskVM = { q: string; sub: string; pending: boolean; answered: boolean; answer: string; askBorder: string; askHead: string; askGlow: string; options: (Option & { n: string })[] };
export type PlanVM = { key: string; planOpen: boolean; planChev: string; planHeadLine: string; planTitle: string; planSub: string; planDone: string; planDoneColor: string; planPct: string; /** The running task: it moves the bar. */ track?: Track; planBar: string; href?: string; tasks: TaskVM[] };
export type ResultVM = {
  resTitle: string; resDur: string; isShipped: boolean; isActive: boolean; isSuperseded: boolean; isIdle: boolean;
  shippedText: string; supersededText: string; resBorder: string; resHead: string;
  changes: { key: number; file: string; stats: string; title: string; sep: string }[]; warns: string[];
  showChecks: boolean; checkLabel: string; checkDetail: string;
  /** The model that made the draft. */ by: string; /** Files that decide how the site is built. */ builds: string[];
  /** The Approve button, for the draft that is being shipped. */
  ship: ActionStatus; shipped: string;
  /** The site is no longer the one this draft was made from. `ask`: Approve was pressed all the same. */
  fit: 'ok' | 'changed' | 'ask' | 'conflict';
};
/** chip text → what to submit (null: nothing) */
export type ChipsVM = { label: string; items: { text: string; send?: string | null; act?: Action }[] };
const ACTION: Record<Action, string> = {
  versions: 'Open versions', edit: 'Edit request', update: 'Update the draft', restore: 'Try again', recheck: 'Check the site again', again: 'Run again',
};

type Base = { id: number; mt: string; time: string };
export type MessageVM =
  | (Base & { type: 'person'; who: string; initials: string; avatar?: string | null; text: string })
  | (Base & { type: 'deploy'; status: string; ver: string; detail: string; who: string })
  | (Base & { type: 'pass'; showHead: boolean; /** Pass is at work on this answer: its logo moves. */ live?: { /** The run. */ track?: Track; /** An agent of the demo is changing a file. */ changing: boolean }; think?: ThinkVM; ask?: AskVM; text?: string; href?: string; plan?: PlanVM; result?: ResultVM; chips?: ChipsVM });

export function threadView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing, working } = d;
  const M = s.messages;
  const cardOf = (id: number | string) => s.cards.find((c) => c.id === Number(id)) as Card;
  const lastId = M.length ? M[M.length - 1].id : null;
  const latestResult: Record<number, number> = {};
  M.forEach((m) => { if (m.kind === 'result') latestResult[m.reqId] = m.id; });
  const planMsg = (id: number) => M.find((x) => x.id === id && x.kind === 'plan') as MessageOf<'plan'>;

  const messages: MessageVM[] = M.map((m, idx) => {
    const prev = M[idx - 1];
    const head = isPassKind(m) && !isPassKind(prev);
    const base: Base = { id: m.id, mt: isPassKind(m) && !head ? '-8px' : '0', time: hm(m.t) };

    if (m.kind === 'person') return { ...base, type: 'person', who: m.who, initials: m.initials, avatar: m.avatar, text: m.text };
    if (m.kind === 'deploy') return { ...base, type: 'deploy', status: m.status, ver: m.ver, detail: m.detail, who: m.who || me().short };

    const pass = { ...base, type: 'pass' as const, showHead: head };

    if (m.kind === 'think') {
      const key = 'think' + m.id;
      // What Pass understood stays on screen after thinking ends; “Thought for …” folds it by hand.
      const open = s.open[key] !== undefined ? s.open[key] : true;
      return {
        ...pass,
        think: {
          key, who: workerName(s), thinking: !m.done, thought: !!m.done,
          dur: m.done ? 'Thought for ' + (m.dur || 0).toFixed(1) + 's' : '',
          open: m.done ? open : true, openRaw: open, chev: open ? '90deg' : '0deg',
          lines: m.lines.slice(0, m.done ? m.lines.length : m.shown), since: ENGINE === 'api' ? m.t : undefined,
        },
      };
    }

    if (m.kind === 'ask') {
      const pending = !m.answer && s.awaiting === m.id;
      return {
        ...pass,
        ask: {
          q: m.q, sub: m.sub, pending, answered: !!m.answer, answer: m.answer || '',
          askBorder: pending ? 'var(--accent-line)' : 'var(--line)', askHead: pending ? 'var(--accent-soft)' : 'transparent', askGlow: pending ? '0 0 0 4px rgba(255,255,255,0.05)' : 'none',
          options: m.options.map((o, i) => ({ ...o, n: String(i + 1) })),
        },
      };
    }

    if (m.kind === 'plan') {
      const ids = Object.keys(m.range).map(Number);
      let doneN = 0, stoppedAny = false;
      const tasks: TaskVM[] = ids.map((id, i) => {
        const c = cardOf(id);
        const rg = m.range[id];
        const runningHere = rg.from != null && rg.to == null;
        let status: CardStatus = c.status;
        if (rg.from == null && !runningHere) status = c.status === 'stopped' ? 'stopped' : 'todo';
        if (rg.to != null && (c.status === 'working' || c.status === 'todo')) status = 'review';
        if (rg.to != null && !rg.stopped) doneN++;
        if (rg.stopped) stoppedAny = true;
        const src = rg.from == null ? [] : c.log.slice(rg.from, rg.to == null ? c.log.length : rg.to);
        const steps: StepVM[] = src.map((l) => ({
          running: false, type: l.type, text: l.text, starts: l.starts,
          color: l.type === 'warn' ? 'var(--warn)' : l.type === 'check' || /\bok\b/.test(l.text) ? 'var(--ok)' : 'var(--muted)',
        }));
        const track = trackOf(s, m, c);
        if (runningHere && c.status === 'working' && !track) {
          const nextLine = c.queue[src.length];
          steps.push({ running: true, type: null, text: nextLine ? nextLine.text.replace(/ ·.*$/, '') + '…' : 'Committing to the draft branch…', color: 'var(--text)' });
        }
        const st = STATE[status] || STATE.todo;
        const key = c.id + ':' + m.id;
        // Steps stay visible after the task finishes (or stops); the row folds them by hand.
        const open = s.open[key] !== undefined ? s.open[key] : true;
        const hasSteps = steps.length > 0 || !!track?.running;
        const took = rg.t1 && rg.t0 != null ? plural(src.length, 'step') + ' · ' + ((rg.t1 - rg.t0) / 1000).toFixed(1) + 's' : '';
        const stats = c.diffHunk && (status === 'review' || status === 'live') ? c.diffHunk.stats : '';
        return {
          key, title: c.title, agent: c.agent, agentColor: SRC_COLOR[c.agent] || 'var(--muted)', sep: i === 0 ? '0' : '1px solid var(--line-soft)',
          status,
          state: status === 'working' ? (!isScripted(c.agent) ? (s.phase === 'building' ? 'Building preview' : 'Working…') : c.queue.length ? 'Step ' + Math.min(src.length + 1, c.queue.length) + ' of ' + c.queue.length : 'Working…') : (status === 'review' || status === 'live') && stats ? '' : st[0],
          stateColor: st[1], titleColor: st[2], bg: status === 'working' ? 'var(--surface-2)' : 'transparent',
          meta: took || c.file || 'draft branch', stats, hasStats: !!stats,
          open: open && hasSteps, openRaw: open, chev: open && hasSteps ? '90deg' : '0deg', steps, track,
          hasLog: src.length > 0, logLabel: 'Full log · ' + c.agent,
        };
      });
      const n = ids.length;
      const pkey = 'plan' + m.id;
      // The plan keeps its tasks and steps open after the work is done; the header folds it by hand.
      const planOpen = s.open[pkey] !== undefined ? s.open[pkey] : true;
      return {
        ...pass,
        text: m.text,
        plan: {
          key: pkey, tasks, href: m.href, track: tasks.find((t) => t.track?.running)?.track,
          planOpen, planChev: planOpen ? '90deg' : '0deg', planHeadLine: planOpen ? '1px solid var(--line-soft)' : '0',
          planTitle: m.revision ? 'Revision' : 'Plan', planSub: n > 1 ? plural(n, 'task') + ' · in parallel' : '1 task',
          planDone: stoppedAny ? 'Stopped · ' + doneN + ' of ' + n + ' done' : doneN === n ? 'All done' : doneN + ' of ' + n + ' done',
          planDoneColor: stoppedAny ? 'var(--muted)' : doneN === n ? 'var(--ok)' : 'var(--muted)',
          planPct: Math.round(((doneN + tasks.filter((t) => t.status === 'working').length * 0.4) / n) * 100) + '%',
          planBar: stoppedAny ? 'var(--line)' : doneN === n ? 'var(--ok)' : 'var(--accent)',
        },
      };
    }

    if (m.kind === 'result') {
      const plan = planMsg(m.planId);
      const cs = Object.keys(plan.range).map(cardOf);
      const active = latestResult[m.reqId] === m.id && !m.shipped && reviewing;
      const superseded = latestResult[m.reqId] !== m.id && !m.shipped;
      const stopped = !m.shipped && !superseded && cs.every((c) => c.status === 'stopped');
      const n = cs.length;
      return {
        ...pass,
        text: m.revision ? 'Done. Your note is in the draft.' : n > 1 ? 'Both changes are in the draft, outlined on the right.' : 'The change is in the draft on the right.',
        result: {
          resTitle: (m.revision ? 'Draft updated' : 'Draft ready') + ' · ' + plural(n, 'change'),
          resDur: 'Worked for ' + m.dur.toFixed(1) + 's',
          isShipped: !!m.shipped, isActive: active, isSuperseded: superseded || stopped, isIdle: !active && !m.shipped && !superseded && !stopped,
          shippedText: m.shipped ? 'Shipped as v' + m.shipped + ' · live on ' + s.siteHost : '',
          supersededText: stopped ? 'Stopped before shipping' : 'Replaced by the updated draft below',
          resBorder: active ? 'var(--accent-line)' : 'var(--line)', resHead: active ? 'var(--accent-soft)' : 'transparent',
          changes: cs.map((c, i) => ({ key: c.id, file: c.file, stats: c.diffHunk ? c.diffHunk.stats : '', title: c.title, sep: i === 0 ? '0' : '1px solid var(--line-soft)' })),
          warns: m.warns || [],
          showChecks: !!(m.checkLabel || s.checks.some((c) => c.status === 'pass')),
          checkLabel: m.checkLabel || (s.checks.filter((c) => c.status === 'pass').length ? s.checks.filter((c) => c.status === 'pass').length + ' checks passed' : ''),
          checkDetail: m.checkDetail || '',
          by: m.by ?? '', builds: cs.flatMap((c) => c.diffHunks ?? []).filter((h) => h.build).map((h) => h.file),
          ship: latestResult[m.reqId] === m.id && m.reqId === s.request?.id ? s.ship : 'idle', shipped: 'Live · v' + s.version,
          fit: !active || !s.fit?.changed ? 'ok' : s.fit.conflict ? 'conflict' : s.sure ? 'ask' : 'changed',
        },
        chips: active && m.chips?.length ? { label: 'Try', items: m.chips.map((t) => ({ text: t, send: t })) } : undefined,
      };
    }

    // text
    const live = m.id === lastId && !busy;
    return {
      ...pass,
      text: m.text,
      href: m.href,
      chips: live && m.actions ? { label: '', items: m.actions.map((act) => ({ text: act === 'edit' && s.fixing.length && !s.ready ? 'Choose findings' : ACTION[act], act })) }
        : live && m.chips ? { label: '', items: m.chips.map((t) => (s.fixing.length ? { text: t, act: 'again' as const } : { text: t, send: s.request ? s.request.text : null })) } : undefined,
    };
  });

  // A change to a draft has no thinking block, but Pass still needs a moment before the run exists.
  const last = M[M.length - 1];
  if (ENGINE === 'api' && s.splitting && last?.kind === 'person') {
    messages.push({
      id: -last.id, mt: '0', time: hm(last.t), type: 'pass', showHead: true,
      think: { key: '', who: workerName(s), thinking: true, thought: false, dur: '', open: false, openRaw: false, chev: '0deg', lines: [], since: last.t },
    });
  }

  if (busy && !s.awaiting) {
    const answer = messages.findLast((m) => m.type === 'pass' && m.showHead);
    const range = M.findLast((m) => m.kind === 'plan')?.range ?? {};
    const changing = working.some((c) => isScripted(c.agent) && c.queue[c.log.length - (range[c.id]?.from ?? 0)]?.type === 'edit');
    if (answer?.type === 'pass') answer.live = { track: runningTrack(s), changing };
  }

  // An audit is told about in an empty chat, and above the fixes that came of it.
  const run = s.geo?.run;
  const audit = !!run && run.id === s.auditShown && s.load === 'ready' && (M.length ? s.fixing.length > 0 && M[0].t >= Date.parse(run.created_at) : !s.openId);

  // status chip
  type Chip = { text: string; color: string; border: string; spin: boolean; dot: boolean };
  let chip: Chip = { text: 'Ready', color: 'var(--muted)', border: 'var(--line)', spin: false, dot: true };
  if (d.phase) chip = { text: d.phase, color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };
  else if (d.thinkingNow) chip = { text: 'Thinking…', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };
  else if (s.splitting) chip = { text: 'Planning…', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };
  else if (s.awaiting) chip = { text: 'Needs your answer', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: false, dot: true };
  else if (working.length) chip = { text: 'Working · ' + plural(working.length, 'agent'), color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };
  else if (busy) chip = { text: s.restore ? 'Going back…' : s.shipping ? 'Shipping…' : 'Finishing…', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };
  else if (reviewing) chip = { text: 'Waiting for your review', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: false, dot: true };
  else if (s.restore?.error || (s.stopped && s.phase === 'failed')) chip = { text: 'Failed', color: 'var(--danger)', border: 'rgba(229,72,77,0.35)', spin: false, dot: true };
  else if (s.stopped) chip = { text: s.phase === 'unchanged' ? 'Nothing changed' : 'Stopped', color: 'var(--muted)', border: 'var(--line)', spin: false, dot: true };
  else if (s.request && s.version) chip = { text: 'Live · v' + s.version, color: 'var(--ok)', border: 'rgba(62,207,142,0.35)', spin: false, dot: true };

  else if (audit && auditing(s.geo)) chip = { text: 'Auditing', color: 'var(--accent-text)', border: 'var(--accent-line)', spin: true, dot: false };

  return {
    empty: M.length === 0,
    audit,
    messages,
    chip,
    threadTitle: s.request?.text ?? s.requests.find((r) => r.id === s.openId)?.text ?? 'New request',
    siteId: s.siteId, still: s.still, opening: !!s.openId,
    siteHost: s.siteHost, load: s.load, hasSite: ENGINE === 'mock' || !!s.siteId,
  };
}
