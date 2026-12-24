import type { ApiStatus } from '../engine/client';
import type { WorkspaceState } from '../engine/types';
import { agentName } from '../models';

/** What the backend is busy with, as the screen says it. */
const PHASE: Partial<Record<ApiStatus, string>> = {
  queued: 'Queued', building: 'Building the preview',
};

/** Who works on the request on screen, or did last: “Codex”. */
export const workerName = (s: WorkspaceState) => agentName(s.catalogue, s.worker);

export function derive(s: WorkspaceState) {
  const r = s.request;
  const mine = r ? s.cards.filter((c) => c.reqId === r.id) : [];
  const thinkingNow = s.messages.some((m) => m.kind === 'think' && !m.done);
  const busy = s.shipping || s.splitting || thinkingNow || s.cards.some((c) => c.status === 'working' || c.status === 'todo') || (!s.ready && mine.some((c) => c.status === 'review'));
  const working = mine.filter((c) => c.status === 'working');
  const queued = mine.filter((c) => c.status === 'working' || c.status === 'todo');
  const review = mine.filter((c) => c.status === 'review');
  const reviewing = s.ready && !busy && review.length > 0;
  const draftOn = s.mode === 'draft';
  const hasDraftChanges = reviewing || (draftOn && review.length > 0);

  const phase = !busy || s.shipping ? undefined : s.phase === 'working' ? workerName(s) + ' is working' : s.phase ? PHASE[s.phase] : undefined;

  return { phase, mine, busy, working, queued, review, reviewing, thinkingNow, draftOn, hasDraftChanges };
}

export type Derived = ReturnType<typeof derive>;
