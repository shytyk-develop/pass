import { ENGINE } from '../config';
import type { WorkspaceState } from '../engine/types';
import { ago, plural } from '../format';
import type { Derived } from './derive';

export type BarVM = {
  bg: string; line: string; review: boolean; working: boolean; live: boolean; question: boolean;
  title: string; sub: string; canRollback: boolean; prevV: number; rbLabel: string; count: string; pct: string;
  logsBtn: string; openHref: string | null;
};

export function barView(s: WorkspaceState, d: Derived): BarVM {
  const { phase, busy, mine, queued, working, review, reviewing, thinkingNow } = d;
  const prev = ENGINE === 'mock' ? s.deployments[1] : undefined; // the API cannot roll back yet
  const last = s.deployments[0];
  const lastWhen = last ? ago(last.at, s.now) : '';
  const B: BarVM = { bg: 'var(--bg)', line: 'var(--line-soft)', review: false, working: false, live: false, question: false, title: '', sub: '', canRollback: false, prevV: 0, rbLabel: '', count: '', pct: '0%', logsBtn: s.tab === 'logs' ? 'Show preview' : 'View logs', openHref: s.prodUrl };
  const liveTitle = s.version ? 'Live · v' + s.version + ' · ' + s.siteHost : 'Live · ' + s.siteHost;
  const liveSub = !last ? 'No deploys yet' : lastWhen === 'just now' ? (last.rollback ? last.title + ' · just now by ' + last.who : 'Deployed just now · approved by ' + last.who) : 'Up to date · last deploy ' + lastWhen;
  let bar: BarVM = { ...B, live: true, title: liveTitle, sub: liveSub, canRollback: !!prev, prevV: prev ? prev.v : 0, rbLabel: prev ? 'Roll back to v' + prev.v : '' };
  if (!s.siteHost) bar = { ...B, live: true, title: 'No site yet', sub: 'Connect a repository to see it here' };
  if (s.awaiting) bar = { ...B, bg: 'var(--accent-soft)', line: 'var(--accent-line)', question: true, title: 'Pass has a question', sub: 'Answer it in the chat and the agents start.' };
  else if (busy) {
    const n = queued.length ? mine.length : 0;
    const doneHere = n ? n - queued.length : 0;
    bar = { ...B, working: true, title: phase ?? (thinkingNow ? 'Pass is reading the request' : s.splitting ? 'Planning the tasks' : s.shipping ? 'Shipping the draft' : 'Agents are writing code'), count: n ? doneHere + ' of ' + plural(n, 'task') : '', pct: n ? Math.round(((doneHere + working.length * 0.4) / n) * 100) + '%' : '6%' };
  } else if (reviewing) bar = { ...B, bg: 'var(--accent-soft)', line: 'var(--accent-line)', review: true, title: 'Draft ready · ' + plural(review.length, 'change') + ' waiting for you' };
  return bar;
}
