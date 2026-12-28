import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { FOLD_MS, GLIDE, moves, resize, still } from '@/lib/fold';

/**
 * Folds its content away and back. `lazy`: shut, there is nothing in it. `live`: what is added to it makes room for
 * itself softly. How it moves, see lib/fold.ts.
 */
export function Fold({ open, id, lazy = false, live = false, className = '', children }: { open: boolean; id?: string; lazy?: boolean; live?: boolean; className?: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [start] = useState(open ? undefined : 0); // from then on the height is not React's
  const [there, setThere] = useState(open);
  if (open && !there) setThere(true);
  const was = useRef(open);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || was.current === open) return;
    was.current = open;
    resize(el, el.offsetHeight, open ? (el.firstElementChild as HTMLElement).offsetHeight : 0, { fade: true, opens: open, done: open ? undefined : () => setThere(false) });
  }, [open]);
  useLayoutEffect(() => {
    const el = box.current, inside = el?.firstElementChild as HTMLElement | null | undefined;
    if (!live || !open || !el || !inside) return;
    let [wide, high] = [inside.offsetWidth, inside.offsetHeight];
    const seen = new ResizeObserver(() => {
      const [w, h] = [inside.offsetWidth, inside.offsetHeight];
      const from = el.style.height ? el.offsetHeight : high;
      const grew = h !== high && w === wide && !moves(inside);
      [wide, high] = [w, h];
      if (grew) resize(el, from, h);
    });
    seen.observe(inside);
    return () => seen.disconnect();
  }, [live, open]);
  return (
    <div ref={box} id={id} className={'overflow-hidden ' + className} style={{ height: start }}>
      <div className="flow-root" inert={!open}>{(there || !lazy) && children}</div>
    </div>
  );
}

/** Some lines of a text, and all of it once it is open. It is broken the same way in both, so no word changes its place. */
export function Lines({ open, lines, className = '', children }: { open: boolean; lines: number; className?: string; children: ReactNode }) {
  const text = useRef<HTMLSpanElement>(null);
  const [full, setFull] = useState(open);
  if (open && !full) setFull(true);
  const was = useRef(open);
  useLayoutEffect(() => {
    const el = text.current;
    if (!el || was.current === open) return;
    was.current = open;
    const few = Math.min(el.scrollHeight, Math.round(lines * parseFloat(getComputedStyle(el).lineHeight)));
    if (open) resize(el, el.style.height ? el.offsetHeight : few, el.scrollHeight);
    else resize(el, el.offsetHeight, few, { done: () => setFull(false) });
  }, [open, lines]);
  useLayoutEffect(() => { if (!full && text.current) text.current.style.height = ''; }, [full]);
  return (
    <span ref={text} className={'overflow-hidden [overflow-wrap:anywhere] ' + className} style={full ? { display: 'block' } : { display: '-webkit-box', WebkitBoxOrient: 'vertical', WebkitLineClamp: lines }}>
      {children}
    </span>
  );
}

/** For a box whose content is exchanged: it goes from the old height to the new one. */
export function useFit<T extends HTMLElement>(what: unknown): RefObject<T | null> {
  const box = useRef<T>(null);
  const high = useRef(0);
  const was = useRef(what);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || was.current === what) return;
    was.current = what;
    el.style.height = '';
    const to = el.offsetHeight;
    if (high.current && to !== high.current) resize(el, high.current, to, { done: () => { el.style.height = ''; } });
  }, [what]);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(() => { high.current = el.offsetHeight; });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return box;
}

/** A list in another order: every line glides to its new place. */
export function useShift<T extends HTMLElement>(order: string): RefObject<T | null> {
  const list = useRef<T>(null);
  const tops = useRef(new Map<Element, number>());
  const was = useRef(order);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el || was.current === order) return;
    was.current = order;
    if (still()) return;
    for (const kid of el.children) {
      const before = tops.current.get(kid), by = before === undefined ? 0 : before - ((kid as HTMLElement).offsetTop - el.offsetTop);
      if (by) kid.animate([{ transform: `translateY(${by}px)` }, { transform: 'none' }], { duration: FOLD_MS - 20, easing: `cubic-bezier(${GLIDE.join()})` });
    }
  }, [order]);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    const look = () => { tops.current = new Map([...el.children].map((kid) => [kid, (kid as HTMLElement).offsetTop - el.offsetTop])); };
    const seen = new ResizeObserver(look);
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  // Another order may have the same height.
  useLayoutEffect(() => {
    const el = list.current;
    if (el) tops.current = new Map([...el.children].map((kid) => [kid, (kid as HTMLElement).offsetTop - el.offsetTop]));
  });
  return list;
}
