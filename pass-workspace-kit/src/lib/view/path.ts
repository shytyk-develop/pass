// The way of the open request to the live site. Only what is known for sure: no step claims a result that nobody
// has checked. The bar under the preview and its windows are made from it.
import { ENGINE } from '../config';
import type { MessageOf, Stage, WorkspaceState } from '../engine/types';
import { ago, plural } from '../format';
import { trackOf, type Track } from './activity';
import { workerName, type Derived } from './derive';

/** `you`: it is the person's turn. */
export type StepState = 'wait' | 'run' | 'you' | 'done' | 'stop';
export type PathStep = {
  state: StepState; value: string; sub: string;
  /** Shows how long it has been running. */ clock?: Track;
  added?: string; removed?: string;
};
/** A stretch of the run. `to`: null while it goes on. `lead`: the agent's own work. */
export type Bar = { key: string; label: string; /** In full. */ title: string; from: number; to: number | null; lead: boolean };
export type Path = {
  agent: PathStep; changes: PathStep; preview: PathStep; live: PathStep;
  /** The model at work, when it is known: “Codex GPT-6.2 Sol”. */ by?: string;
  /** How long it worked. */ time?: string;
  /** What the time went into. */ bars?: Bar[];
  /** Its run on GitHub. */ run?: string;
  /** Why it did not work out, in the words of the chat. */ reason?: string;
  /** Why the approved draft is not live. */ shipReason?: string;
};

const LATE = ['save', 'deploy', 'build'];
const span = (ms: number) => { const s = Math.round(ms / 1000); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };

/** How long the agents worked. Undefined when the run did not report when it ended. */
function workTime(plan: MessageOf<'plan'> | undefined, track: Track | undefined): string | undefined {
  if (track) {
    if (!track.spans.some((x) => x.stage === 'save')) return undefined;
    return span(track.spans.filter((x) => x.stage === 'setup' || x.stage === 'work').reduce((n, x) => n + (x.to ?? x.from) - x.from, 0));
  }
  const ranges = Object.values(plan?.range ?? {});
  const from = ranges.flatMap((r) => r.t0 ?? []), to = ranges.flatMap((r) => r.t1 ?? []);
  return ENGINE === 'mock' && from.length && from.length === to.length ? span(Math.max(...to) - Math.min(...from)) : undefined;
}

/** What each part is called, in short and in full. */
const SPENT: Record<Stage, [string, string]> = {
  queue: ['Queue', 'Waiting for a free machine'], setup: ['Setup', 'Getting the project ready'], work: ['{agent}', '{agent} at work'],
  save: ['Save', 'Saving the changes'], deploy: ['Hosting', 'Waiting for the hosting'], build: ['Build', 'Building the draft'],
};
/** Undefined when the times do not add up: then nothing is claimed. */
function barsOf(s: WorkspaceState, plan: MessageOf<'plan'> | undefined, track: Track | undefined): Bar[] | undefined {
  const said = (text: string) => text.replace('{agent}', track?.who ?? '');
  const bars: Bar[] = track
    ? track.spans.map(({ stage, from, to }) => ({ key: stage, label: said(SPENT[stage][0]), title: said(SPENT[stage][1]), from, to, lead: stage === 'work' }))
    : ENGINE !== 'mock' || !plan ? [] : Object.entries(plan.range).flatMap(([id, x]) => {
      const title = s.cards.find((c) => c.id === +id)?.title ?? '';
      return x.t0 ? [{ key: id, label: title, title, from: x.t0, to: x.t1 ?? null, lead: true }] : [];
    });
  if (!bars.length || bars.some((b) => b.to !== null && b.to < b.from)) return undefined;
  return bars.filter((b) => b.to === null || b.to - b.from >= 500);
}

export function pathView(s: WorkspaceState, d: Derived): Path | null {
  if (!s.request || s.restore) return null; // going back to a version is only publishing, without a draft
  const working = d.busy && !s.shipping;
  // What came before the last message belongs to an earlier request, or to the draft before this change.
  const mine = s.messages.slice(s.messages.findLastIndex((m) => m.kind === 'person') + 1);
  const plan = mine.findLast((m) => m.kind === 'plan');
  const result = mine.findLast((m) => m.kind === 'result');
  const track = plan && s.cards.filter((c) => c.id in plan.range).map((c) => trackOf(s, plan, c)).find((t) => t);
  const stage = track?.spans[track.spans.length - 1].stage;
  const failed = s.phase === 'failed' ? 'Failed' : 'Stopped';
  const unchanged = s.stopped && s.phase === 'unchanged';
  /** The agents are done with this version, whatever comes after. */
  const made = working || s.stopped ? !!stage && LATE.includes(stage) || (!track && !!plan && working && !d.queued.length) : true;
  const live = d.mine.find((c) => c.status === 'live');
  const reverted = !live && d.mine.some((c) => c.status === 'reverted');
  // The last change came to nothing, and the draft from before it is still there.
  const kept = d.reviewing && !!plan && Object.values(plan.range).some((r) => r.stopped);

  const agent: PathStep = { state: 'done', value: 'Finished', sub: '' };
  if (s.awaiting) Object.assign(agent, { state: 'you', value: 'Has a question', sub: 'answer it in the chat' });
  else if (kept) Object.assign(agent, { state: 'stop', value: 'Stopped', sub: 'the draft is kept' });
  else if (unchanged) { /* finished: there was nothing to do */ }
  else if (!made && s.stopped) Object.assign(agent, { state: 'stop', value: failed, sub: 'the chat says why' });
  else if (!made) Object.assign(agent, { state: 'run', value: !plan ? 'Starting' : stage === 'queue' ? 'In the queue' : 'Working', sub: plan ? '' : 'reading the request', clock: track });

  const hunks = d.mine.filter((c) => ['review', 'live'].includes(c.status)).flatMap((c) => c.diffHunks ?? c.diffHunk ?? []);
  const sum = (sign: RegExp) => hunks.reduce((n, h) => n + Number(sign.exec(h.stats)?.[1] ?? 0), 0);
  const changes: PathStep = { state: 'wait', value: 'Waiting', sub: 'for ' + (track || ENGINE === 'api' ? workerName(s) : 'the agents') };
  if (unchanged) Object.assign(changes, { state: 'done', value: 'No changes', sub: 'the files are the same' });
  else if (s.stopped && !made) Object.assign(changes, { value: 'None', sub: 'nothing was saved' });
  else if (!made || s.awaiting) { /* still to come */ }
  else if (working || s.stopped) Object.assign(changes, stage === 'save' && working ? { state: 'run', value: 'Saving', sub: 'to the draft branch' } : { state: 'done', value: 'Saved', sub: 'in the draft branch' });
  else if (reverted) Object.assign(changes, { value: 'Rolled back', sub: 'they are not on the live site' });
  else if (hunks.length) {
    const removed = sum(/[−-](\d+)/);
    Object.assign(changes, { state: 'done', value: plural(new Set(hunks.map((h) => h.file)).size, 'file'), sub: '', added: '+' + sum(/\+(\d+)/), removed: removed ? '−' + removed : '' });
  } else Object.assign(changes, result?.warns.length ? { state: 'done', value: 'No changes', sub: 'the files are the same' } : { value: 'Not loaded yet', sub: '' });

  const release = s.deployments.find((x) => x.v === live?.ver);
  const passed = s.checks.filter((c) => c.status === 'pass').length;
  const preview: PathStep = { state: 'wait', value: 'Waiting', sub: 'for the changes' };
  if (s.stopped) Object.assign(preview, made && !unchanged ? { state: 'stop', value: failed, sub: 'the chat says why' } : { value: 'None', sub: 'there is no draft' });
  else if (!made || s.awaiting) { /* still to come */ }
  else if (working) {
    if (stage === 'deploy') Object.assign(preview, { state: 'run', value: 'Starting', sub: 'waiting for the hosting' });
    else if (stage !== 'save') Object.assign(preview, { state: 'run', value: 'Building', sub: track ? 'on the hosting' : 'and checking it' });
  } else if (live || reverted) Object.assign(preview, { state: 'done', value: 'Approved', sub: release ? 'by ' + release.who : '' });
  else if (s.previewUrl) Object.assign(preview, { state: 'done', value: 'Ready', sub: '' });
  else if (ENGINE === 'mock') Object.assign(preview, { state: 'done', value: 'Ready', sub: passed ? plural(passed, 'check') + ' passed' : '' });
  else Object.assign(preview, { value: 'No preview', sub: 'the hosting built none' });

  const out: PathStep = { state: 'wait', value: 'Waiting', sub: 'for your approval' };
  if (s.shipping) Object.assign(out, { state: 'run', value: 'Publishing', sub: s.siteHost });
  else if (live) Object.assign(out, { state: 'done', value: live.ver === s.version ? 'Live now' : 'Published', sub: release ? 'v' + release.v + ' · ' + ago(release.at, s.now) : '' });
  else if (reverted) Object.assign(out, { state: 'stop', value: 'Rolled back', sub: s.version ? 'visitors see v' + s.version : '' });
  else if (s.stopped) Object.assign(out, { value: 'Unchanged', sub: s.version ? 'visitors see v' + s.version : 'visitors see no change' });
  else if (d.reviewing) Object.assign(out, { state: 'you', value: 'Your turn', sub: 'approve or ask for changes' });

  const why = mine.findLast((m) => m.kind === 'text');
  return {
    agent, changes, preview, live: out,
    by: plan?.by ?? result?.by,
    time: made ? workTime(plan, track) : undefined, bars: barsOf(s, plan, track),
    run: plan?.href ?? why?.href,
    reason: (s.stopped && !unchanged) || kept ? why?.text : undefined,
    shipReason: d.reviewing && !kept && result && why && why.id > result.id ? why.text : undefined,
  };
}
