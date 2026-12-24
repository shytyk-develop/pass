'use client';
import { useLayoutEffect, useRef } from 'react';
import { progressAt, type Track } from '@/lib/view/activity';

/** Seconds into a stage at which the way of the bar is fixed; it moves evenly in between. */
const POINTS = [0.9, 2, 3.5, 5.5, 8, 11, 15, 20, 24, 29, 35, 43, 53, 66, 82, 105, 140, 200, 300, 500, 1200];
const EASE = 'cubic-bezier(.32,.72,0,1)';
const at = (percent: number) => ({ transform: `translateX(${percent - 100}%)` });

/**
 * The bar of a running task. Its whole way through a stage is one animation, worked out in advance: it glides without
 * the page having to push it. Without a track it goes to `pct`.
 */
export function Bar({ track, pct, color = 'var(--accent)' }: { track?: Track; pct: string; color?: string }) {
  const el = useRef<HTMLSpanElement>(null);
  const shown = useRef(false);
  const span = track?.spans[track.spans.length - 1];
  const stage = span?.stage;
  const from = span?.from ?? 0;
  const pace = track?.pace ?? 0;
  const end = parseFloat(pct);

  useLayoutEffect(() => {
    const node = el.current;
    if (!node) return;
    const now = Date.now();
    const goal = (after: number) => (stage ? progressAt(stage, from, pace, now + after * 1000) : end);
    const width = node.offsetWidth;
    const here = shown.current && width ? 100 + (new DOMMatrix(getComputedStyle(node).transform).m41 / width) * 100 : goal(0);
    shown.current = true;
    node.getAnimations().forEach((a) => { if (a.id === 'bar') a.cancel(); });
    const total = stage ? POINTS[POINTS.length - 1] : 0.9;
    node.animate(
      [
        { ...at(here), offset: 0, easing: EASE },
        ...(stage ? POINTS : [total]).map((s) => ({ ...at(Math.max(here, goal(s))), offset: s / total, easing: 'linear' })),
      ],
      { id: 'bar', duration: total * 1000, fill: 'forwards' },
    );
  }, [stage, from, pace, end]);

  return <span ref={el} className="block w-full h-full rounded-[2px]" style={{ background: color, transition: 'background-color .4s ease' }} />;
}
