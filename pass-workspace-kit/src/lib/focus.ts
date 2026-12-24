// Elements the keyboard shortcuts and flows move focus to, registered with callback refs.
const nodes: { composer: HTMLInputElement | null; search: HTMLInputElement | null; previewScroll: HTMLDivElement | null; agent: HTMLElement | null } = {
  composer: null, search: null, previewScroll: null, agent: null,
};

export function bindComposer(el: HTMLInputElement | null) { nodes.composer = el; }
export function bindSearch(el: HTMLInputElement | null) { nodes.search = el; }
export function bindPreviewScroll(el: HTMLDivElement | null) { nodes.previewScroll = el; }

export function bindAgent(el: HTMLElement | null) { nodes.agent = el; }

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

export function scrollToAgent() {
  requestAnimationFrame(() => nodes.agent?.scrollIntoView({ block: 'center', behavior: 'smooth' }));
}

export function scrollPreviewTop() {
  requestAnimationFrame(() => nodes.previewScroll?.scrollTo({ top: 0, behavior: 'smooth' }));
}
