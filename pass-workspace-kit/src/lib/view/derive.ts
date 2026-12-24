import type { ApiStatus } from '../engine/client';
import type { WorkspaceState } from '../engine/types';

/** What the backend is busy with, as the screen says it. */
const PHASE: Partial<Record<ApiStatus, string>> = {
  queued: 'Queued', working: 'Claude is working', building: 'Building the preview',
};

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

  const phase = !busy || s.shipping ? undefined : s.stopping ? 'Stopping' : s.phase ? PHASE[s.phase] : undefined;

  return { phase, mine, busy, working, queued, review, reviewing, thinkingNow, draftOn, hasDraftChanges };
}

export type Derived = ReturnType<typeof derive>;
