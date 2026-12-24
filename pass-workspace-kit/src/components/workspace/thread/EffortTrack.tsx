import { useEffect, useRef, type KeyboardEvent, type PointerEvent, type Ref } from 'react';
import { animate, motion, useMotionValue, useReducedMotion, useTransform } from 'motion/react';
import { DEFAULT_EFFORT, EFFORTS } from '@/lib/models';
import { arrive, drawTrail, SIDE, TRACK, type Trail } from './effortTrail';

const LAST = EFFORTS.length - 1;
const ROOM = TRACK.width - TRACK.thumb;
const SPRING = { type: 'spring', stiffness: 620, damping: 32 } as const; // a small, quick overshoot
const clamp = (x: number, from: number, to: number) => Math.min(to, Math.max(from, x));

/** The levels as a track with ticks. The thumb follows the pointer and snaps to a level; from the last one a trail grows. */
export function EffortTrack({ at, open, pick, ref }: { at: number; open: boolean; pick: (at: number) => void; ref: Ref<HTMLDivElement> }) {
  const still = useReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null);
  const trail = useRef<Trail>({ grown: 0, burst: -1, sparks: [] });
  const before = useRef(at);
  const held = useRef(false);
  /** Where the thumb is, in levels. */
  const place = useMotionValue(at);
  const x = useTransform(place, (p) => (clamp(p, -0.08, LAST + 0.08) / LAST) * ROOM);

  const go = (to: number) => { if (still) place.jump(to); else animate(place, to, SPRING); };
  useEffect(() => {
    if (held.current) return;
    if (still) { place.jump(at); return; }
    const move = animate(place, at, SPRING);
    return () => move.stop();
  }, [at, still, place]);

  const max = at === LAST;
  useEffect(() => {
    const came = max && before.current !== at; // not when the slider opens with it
    before.current = at;
    const c = canvas.current?.getContext('2d');
    const t = trail.current;
    if (!open || !c) { t.grown = 0; t.sparks = []; return; }
    const scale = window.devicePixelRatio || 1;
    c.canvas.width = (TRACK.width + SIDE.x * 2) * scale;
    c.canvas.height = (TRACK.height + SIDE.y * 2) * scale;
    c.setTransform(scale, 0, 0, scale, SIDE.x * scale, SIDE.y * scale);
    let frame = 0, last = 0, landed = max && !came;
    const step = (now: number) => {
      const passed = last ? Math.min(0.05, (now - last) / 1000) : 0;
      last = now;
      if (max && !landed && place.get() >= LAST - 0.12) {
        landed = true;
        if (!still) arrive(t, now);
      }
      const goal = max && landed ? 1 : 0;
      t.grown = still ? goal : goal ? Math.min(1, t.grown + passed / 0.6) : Math.max(0, t.grown - passed / 0.35);
      drawTrail(c, t, { thumb: x.get(), now, passed, growing: max, still: !!still });
      if (still ? max && !landed : max || t.grown > 0 || t.sparks.length) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [at, max, open, still, place, x]);

  const placeOf = (e: PointerEvent) => {
    const r = e.currentTarget.getBoundingClientRect();
    return clamp((e.clientX - r.left - TRACK.thumb / 2) / ROOM, 0, 1) * LAST;
  };
  const over = (p: number) => { if (Math.round(p) !== at) pick(Math.round(p)); };
  function onDown(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    held.current = true;
    const p = placeOf(e);
    go(p); // it glides to the pointer instead of jumping
    over(p);
  }
  function onMove(e: PointerEvent) {
    if (!held.current || !(e.movementX || e.movementY)) return;
    const p = placeOf(e);
    place.stop();
    place.set(p);
    over(p);
  }
  function onUp(e: PointerEvent) {
    if (!held.current) return;
    held.current = false;
    const to = Math.round(placeOf(e));
    go(to);
    over(to);
  }
  function onKey(e: KeyboardEvent) {
    const to = { ArrowRight: at + 1, ArrowUp: at + 1, ArrowLeft: at - 1, ArrowDown: at - 1, Home: 0, End: LAST }[e.key];
    if (to === undefined || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    over(clamp(to, 0, LAST));
  }

  return (
    <div
      ref={ref} role="slider" tabIndex={0} aria-label="Effort" aria-valuemin={0} aria-valuemax={LAST} aria-valuenow={at} aria-valuetext={EFFORTS[at].name}
      onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onKeyDown={onKey}
      className="effort-track" data-max={max} style={{ width: TRACK.width, height: TRACK.height }}
    >
      {EFFORTS.map((e, i) => <i key={e.id} data-usual={e.id === DEFAULT_EFFORT} style={{ left: TRACK.thumb / 2 + (i / LAST) * ROOM }} />)}
      <canvas ref={canvas} aria-hidden="true" style={{ left: -SIDE.x, top: -SIDE.y, width: TRACK.width + SIDE.x * 2, height: TRACK.height + SIDE.y * 2 }} />
      <motion.b style={{ x, width: TRACK.thumb }} />
    </div>
  );
}
