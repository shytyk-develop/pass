// How long Claude usually works, in seconds. A guess at first, then learned from the runs seen in this browser.
import type { ClaudeEffort, ClaudeModel } from './models';

const GUESS: Record<ClaudeModel, number> = { haiku: 50, sonnet: 90, opus: 150 };
const LONGER: Record<ClaudeEffort, number> = { low: 0.7, medium: 1, high: 1.4, xhigh: 2, max: 3 };
const key = (model: ClaudeModel, effort: ClaudeEffort) => 'pass-pace:' + model + (effort === 'medium' ? '' : ':' + effort);
const sane = (seconds: number) => Math.min(900, Math.max(20, Math.round(seconds)));

/** No effort: from before it could be chosen, so it was the usual one. */
export function paceOf(model: ClaudeModel | null, effort: ClaudeEffort | null): number {
  const m = model ?? 'sonnet', e = effort ?? 'medium';
  const guess = GUESS[m] * LONGER[e];
  try { return sane(Number(localStorage.getItem(key(m, e))) || guess); } catch { return sane(guess); }
}

export function learnPace(model: ClaudeModel | null, effort: ClaudeEffort | null, seconds: number) {
  if (!model || !(seconds > 0)) return;
  try { localStorage.setItem(key(model, effort ?? 'medium'), String(sane(paceOf(model, effort) * 0.6 + seconds * 0.4))); } catch { /* not remembered */ }
}
