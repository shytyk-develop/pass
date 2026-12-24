// Elements the keyboard shortcuts and flows move focus to, registered with callback refs.
const nodes: { composer: HTMLInputElement | null; search: HTMLInputElement | null; result: HTMLElement | null } = {
  composer: null, search: null, result: null,
};

export function bindComposer(el: HTMLInputElement | null) { nodes.composer = el; }
export function bindSearch(el: HTMLInputElement | null) { nodes.search = el; }
/** The card of the draft that waits for approval. */
export function bindResult(el: HTMLElement | null) { nodes.result = el; }

type Field = 'composer' | 'search';

/** Focus now (inside effects / handlers). */
export function focusNow(target: Field) {
  const el = nodes[target];
  if (el && !el.disabled) { el.focus(); if (target === 'search') el.select(); }
}

/** Focus after React has committed (the input may be re-enabled by the same update). */
export function focus(target: Field) {
  requestAnimationFrame(() => focusNow(target));
}

/** Nothing has focus, or `target` has it. */
export function focusIsFree(target: Field) {
  const a = document.activeElement;
  return !a || a === document.body || a === nodes[target];
}

/** Scroll the chat to the draft that waits for approval. It lights up, because it may be on screen already. */
export function showResult() {
  const el = nodes.result;
  if (!el) return;
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ block: 'center', behavior: still ? 'auto' : 'smooth' });
  el.focus({ preventScroll: true });
  el.animate([{ boxShadow: '0 0 0 0 rgba(255,255,255,0)' }, { boxShadow: '0 0 0 5px rgba(255,255,255,0.16)', offset: 0.35 }, { boxShadow: '0 0 0 0 rgba(255,255,255,0)' }], { duration: 1400, easing: 'ease-out' });
}
