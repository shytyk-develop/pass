// What opens and shuts, moves here: all heights in one loop, together with the scroll position. So what was pressed stays
// under the pointer, whatever opens below it or shuts above it at the same time.
import { cubicBezier } from 'motion/react';

export const FOLD_MS = 460;
export const GLIDE = [0.3, 0.5, 0, 1] as const;
const ease = cubicBezier(...GLIDE);
/** A press explains what changes so soon after it. */
const PRESS_MS = 300;
/** So much of what opens is to be seen, as a share of the window. If there is less room, the pressed line goes up a little. */
const SEEN = 0.4;

export const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

type Job = { from: number; to: number; start: number; fade: [from: number, to: number] | null; done?: () => void };
/** What stays where it is. `by`: how far it goes up on the way, if it has to. null: only what moves it is made up for. */
type Hold = { el: Element; box: HTMLElement; from: number; by: number | null; start: number };

const jobs = new Map<HTMLElement, Job>();
let hold: Hold | null = null;
let frame = 0;
/** What has just come to rest: its last step is still being told to whoever watches. */
let rested: { el: Element; at: number }[] = [];
let pressed: { el: Element; at: number } | null = null;

if (typeof document !== 'undefined') {
  // Enter and Space come as a click too.
  document.addEventListener('click', (e) => { if (e.target instanceof Element) pressed = { el: e.target.closest('button,a,label') ?? e.target, at: performance.now() }; }, true);
  // Whoever scrolls decides where to look.
  const free = () => { if (hold) hold.by = null; };
  for (const name of ['wheel', 'touchmove'] as const) document.addEventListener(name, free, { passive: true, capture: true });
}

const topOf = (el: Element) => el.getBoundingClientRect().top;
function scrollerOf(el: Element): HTMLElement | null {
  for (let at = el.parentElement; at; at = at.parentElement) if (/auto|scroll/.test(getComputedStyle(at).overflowY)) return at;
  return null;
}

function tick(now: number) {
  frame = 0;
  rested = rested.filter((x) => now - x.at < 50);
  if (hold && !hold.el.isConnected) hold = null;
  const was = hold && topOf(hold.el);
  const over: (() => void)[] = [];
  for (const [el, job] of jobs) {
    const part = Math.min(1, Math.max(0, (now - job.start) / FOLD_MS)), p = ease(part);
    const end = part === 1 || !el.isConnected;
    // Whole pixels: otherwise the lines below tremble. Opened, it has its own height again.
    el.style.height = end && job.to > job.from ? '' : Math.round(job.from + (job.to - job.from) * (end ? 1 : p)) + 'px';
    const inside = el.firstElementChild;
    if (job.fade && inside instanceof HTMLElement) inside.style.opacity = end && job.fade[1] === 1 ? '' : String(job.fade[0] + (job.fade[1] - job.fade[0]) * Math.min(1, part * 1.5));
    if (!end) continue;
    jobs.delete(el);
    rested.push({ el, at: now });
    if (job.done) over.push(job.done);
  }
  let going = jobs.size > 0;
  if (hold && was !== null) {
    const part = Math.min(1, Math.max(0, (now - hold.start) / FOLD_MS));
    const goal = hold.by === null ? was : hold.from - hold.by * ease(part);
    const off = Math.round(topOf(hold.el) - goal);
    if (off) hold.box.scrollTop += off;
    if (hold.by !== null && part < 1) going = true;
    if (!going) hold = null;
  }
  over.forEach((done) => done());
  if (going) frame ||= requestAnimationFrame(tick);
}

function run() {
  // Several things change in one go: they all start with the same frame.
  if (still()) { queueMicrotask(() => { if (jobs.size || hold) tick(Infinity); }); return; }
  frame ||= requestAnimationFrame(tick);
}

/** Is something moving inside of it, or was it just now? */
export const moves = (el: Element) => [...jobs.keys()].some((x) => el.contains(x)) || rested.some((x) => performance.now() - x.at < 50 && el.contains(x.el));

/** From one height to another. `fade`: what is inside comes or goes with it. `opens`: it is to be seen. */
export function resize(el: HTMLElement, from: number, to: number, { fade = false, opens = false, done }: { fade?: boolean; opens?: boolean; done?: () => void } = {}) {
  const start = performance.now();
  const inside = el.firstElementChild;
  const seen = inside instanceof HTMLElement && inside.style.opacity ? Number(inside.style.opacity) : opens && !from ? 0 : 1;
  el.style.height = from + 'px';
  if (fade && inside instanceof HTMLElement) inside.style.opacity = String(seen);
  // It may grow while it is still coming in: then it goes on with that too.
  const shows = fade ? (to ? 1 : 0) : jobs.get(el)?.fade?.[1];
  jobs.set(el, { from, to, start, done, fade: shows === undefined ? null : [seen, shows] });

  const by = pressed && start - pressed.at < PRESS_MS && pressed.el.isConnected ? pressed.el.closest('[data-keep]') ?? pressed.el : null;
  const box = by && scrollerOf(by);
  if (by && box?.contains(el)) {
    if (hold?.el !== by) hold = { el: by, box, from: topOf(by), by: null, start };
    if (opens) {
      const view = box.getBoundingClientRect();
      const lacks = Math.min(to, view.height * SEEN) - (view.bottom - topOf(el));
      const up = Math.min(lacks, topOf(by) - view.top);
      hold = { el: by, box, from: topOf(by), by: up > 1 ? up : null, start };
    }
  }
  run();
}

/** Brings something to the top of what it scrolls in. `now`: without the way there. */
export function bring(el: Element, now = false) {
  const box = scrollerOf(el);
  if (!box) return;
  const by = topOf(el) - box.getBoundingClientRect().top;
  if (now) { box.scrollTop += by; return; }
  hold = { el, box, from: topOf(el), by, start: performance.now() };
  run();
}
