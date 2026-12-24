// How long an agent usually works, in seconds. A guess at first, then learned from the runs seen in this browser.
import type { Provider } from './models';

/** By the place in the provider's list: the quick model, the usual one, the strong one. */
const GUESS = [50, 90, 150];
const LONGER: Record<string, number> = { low: 0.7, medium: 1, high: 1.4, xhigh: 2, max: 3 };
const key = (model: string, effort: string) => 'pass-pace:' + model + (effort === 'medium' ? '' : ':' + effort);
const sane = (seconds: number) => Math.min(900, Math.max(20, Math.round(seconds)));

/** No effort: the model has none, or it is from before it could be chosen. */
export function paceOf(provider: Provider | undefined, model: string | null, effort: string | null): number {
  const m = model || provider?.model || '', e = effort || 'medium';
  const guess = (GUESS[provider?.models.findIndex((x) => x.id === m) ?? 1] ?? 90) * (LONGER[e] ?? 1);
  try { return sane(Number(localStorage.getItem(key(m, e))) || guess); } catch { return sane(guess); }
}

export function learnPace(provider: Provider | undefined, model: string | null, effort: string | null, seconds: number) {
  if (!model || !(seconds > 0)) return;
  try { localStorage.setItem(key(model, effort || 'medium'), String(sane(paceOf(provider, model, effort) * 0.6 + seconds * 0.4))); } catch { /* not remembered */ }
}
