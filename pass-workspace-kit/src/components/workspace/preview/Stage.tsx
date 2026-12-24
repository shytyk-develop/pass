'use client';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { animate, clamp, motion, useMotionValue, useMotionValueEvent, useReducedMotion, useTransform, type MotionValue } from 'motion/react';
import { Monitor, Phone, Tablet } from '../icons';

const PHONE = { width: 390, height: 844 };
const COMPUTER = 1280;
const DEVICES = [{ name: 'Computer', width: COMPUTER, Icon: Monitor }, { name: 'Tablet', width: 768, Icon: Tablet }, { name: 'Phone', width: PHONE.width, Icon: Phone }];
/** From this width of the page on it is rather this device than the next smaller one. */
const deviceAt = (width: number) => (width > 1024 ? 0 : width > 580 ? 1 : 2);

/** The rim of a device, and the room beside it for the handle: less where there is little. */
const RIM = 4;
const sideOf = (w: number) => (w < 420 ? 14 : 22);
/** A device this near to a pull holds on to it: a small part of the way, whatever the room. */
const magnetOf = (way: number) => Math.min(9, 1 + way * 0.03);
const GLIDE = { type: 'spring', stiffness: 260, damping: 33 } as const;
const mix = (a: number, b: number, k: number) => a + (b - a) * k;

/** What was chosen stays for the next time the window opens. 0 is a phone, 1 a computer. */
let kept = 1;
const keep = (to: number) => { kept = to; return to; };

type Room = { w: number; h: number };
/** The smallest and the largest device that fit, on the outside, and the width of the page on the largest. */
function fit({ w, h }: Room) {
  const wide = Math.max(1, w - 2 * sideOf(w));
  const tall = Math.min(h, PHONE.height + 2 * RIM);
  const narrow = Math.min(wide, (tall - 2 * RIM) * (PHONE.width / PHONE.height) + 2 * RIM);
  return { wide, narrow, tall, low: Math.min(h, wide * 1.05), page: Math.max(COMPUTER, wide - 2 * RIM) };
}
/** In the middle of the room, with both edges on whole pixels of the screen: so the rim is equally thick all around. */
const even = (size: number, room: number) => {
  const dots = typeof window === 'undefined' ? 1 : window.devicePixelRatio || 1;
  return room - (2 * Math.round(((room - size) / 2) * dots)) / dots;
};
/** The device at a point between the two. The page gets wider faster than the device, so a computer is seen from further away. */
function deviceOf(at: number, room: Room) {
  const f = fit(room);
  const width = even(mix(f.narrow, f.wide, at), room.w), height = even(mix(f.tall, f.low, at), room.h);
  const page = Math.round(mix(PHONE.width, f.page, at));
  const scale = Math.max(0.01, width - 2 * RIM) / page;
  return { width, height, page, scale, long: Math.max(0, height - 2 * RIM) / scale };
}
/** A phone has the roundest corners. */
const roundOf = (at: number) => mix(30, 12, Math.min(1, at * 2.2));
const pointOf = (page: number, room: Room) => clamp(0, 1, (page - PHONE.width) / (fit(room).page - PHONE.width));

/** The width of the screen: a number that the switch, the handles and the arrow keys all move. */
export function useScreen() {
  const at = useMotionValue(kept);
  const w = useMotionValue(0), h = useMotionValue(0);
  const page = useTransform([at, w, h], ([a, rw, rh]: number[]) => deviceOf(a, { w: rw, h: rh }).page);
  const still = useReducedMotion();
  const go = (width: number) => {
    const to = keep(pointOf(width, { w: w.get(), h: h.get() }));
    if (still) at.jump(to); else animate(at, to, GLIDE);
  };
  return { at, w, h, page, go };
}
type Screen = ReturnType<typeof useScreen>;

/** Computer, tablet, phone. The thumb lies where the width is, also in between while somebody pulls. */
export function Devices({ screen: { page, go } }: { screen: Screen }) {
  const [on, setOn] = useState(() => deviceAt(page.get()));
  useMotionValueEvent(page, 'change', (w) => setOn(deviceAt(w)));
  const thumb = useTransform(page, [PHONE.width, 768, COMPUTER], [80, 40, 0]);
  return (
    <div role="group" aria-label="Screen" className="relative flex-none flex p-[3px] rounded-[9px] bg-surface border border-line-soft">
      <motion.span className="absolute top-[3px] left-[3px] w-[40px] h-[26px] rounded-[6px] bg-surface-2 shadow-[0_0_0_1px_var(--line)]" style={{ x: thumb }} />
      {DEVICES.map(({ name, width, Icon }, i) => (
        <button key={name} onClick={() => go(width)} aria-pressed={on === i} aria-label={name} title={name} className={'ease relative w-[40px] h-[26px] rounded-[6px] border-0 bg-transparent grid place-items-center ' + (on === i ? 'text-text' : 'text-muted hover:text-text')}>
          <Icon size={15} sw={1.8} />
        </button>
      ))}
    </div>
  );
}

/** How wide the page is now, in its own pixels. There is no room for it on the narrowest panel. */
export function PageWidth({ page }: { page: MotionValue<number> }) {
  const text = useTransform(page, (w) => Math.round(w) + ' px');
  return <motion.span className="mono hidden @min-[400px]/dock:block flex-none w-[56px] text-[12px] text-muted tabular-nums">{text}</motion.span>;
}

/**
 * The page on a screen that is as large as the room allows. Either side can be pulled: the other one follows, and the
 * page is laid out anew for its width all the way from a computer to a phone.
 */
export function Stage({ screen: { at, w, h, page, go }, children }: { screen: Screen; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(() => { w.set(el.clientWidth); h.set(el.clientHeight); setReady(true); });
    seen.observe(el);
    return () => seen.disconnect();
  }, [w, h]);

  const parts = [at, w, h];
  const width = useTransform(parts, ([a, rw, rh]: number[]) => deviceOf(a, { w: rw, h: rh }).width);
  const height = useTransform(parts, ([a, rw, rh]: number[]) => deviceOf(a, { w: rw, h: rh }).height);
  const scale = useTransform(parts, ([a, rw, rh]: number[]) => deviceOf(a, { w: rw, h: rh }).scale);
  const long = useTransform(parts, ([a, rw, rh]: number[]) => deviceOf(a, { w: rw, h: rh }).long);
  const outer = useTransform(at, roundOf), inner = useTransform(at, (a) => roundOf(a) - RIM);

  const [pulled, setPulled] = useState(false);
  const pull = (wants: number) => {
    const room = { w: w.get(), h: h.get() }, f = fit(room);
    if (f.wide - f.narrow < 1) return;
    const holds = DEVICES.map((d) => mix(f.narrow, f.wide, pointOf(d.width, room))).find((x) => Math.abs(x - wants) < magnetOf(f.wide - f.narrow));
    at.set(keep(clamp(0, 1, ((holds ?? wants) - f.narrow) / (f.wide - f.narrow))));
  };
  const hand = { begin: () => { at.stop(); setPulled(true); return width.get(); }, pull, end: () => setPulled(false), pulled, page, go };

  return (
    <div ref={box} className="h-full grid place-items-center overflow-hidden">
      {ready && (
        <motion.div className="relative" style={{ width, height }}>
          <motion.div className="w-full h-full bg-[#303030]" style={{ borderRadius: outer, padding: RIM }}>
            <motion.div className="relative w-full h-full overflow-hidden bg-surface" style={{ borderRadius: inner }}>
              <motion.div className={'absolute top-0 left-0' + (pulled ? ' pointer-events-none select-none' : '')} style={{ width: page, height: long, scale, originX: 0, originY: 0 }}>{children}</motion.div>
            </motion.div>
          </motion.div>
          <Hand side={-1} {...hand} />
          <Hand side={1} {...hand} />
        </motion.div>
      )}
    </div>
  );
}

type HandProps = {
  side: 1 | -1; pulled: boolean; page: MotionValue<number>;
  /** Gives the width that the device has. */ begin: () => number;
  pull: (width: number) => void; end: () => void; go: (page: number) => void;
};

/** One side of the device. The right one can be moved with the arrow keys too. */
function Hand({ side, pulled, page, begin, pull, end, go }: HandProps) {
  const from = useRef<{ x: number; width: number } | null>(null);
  const el = useRef<HTMLDivElement>(null);
  const [first] = useState(() => Math.round(page.get()));
  useMotionValueEvent(page, 'change', (now) => {
    if (side < 0) return;
    el.current?.setAttribute('aria-valuenow', String(Math.round(now)));
    el.current?.setAttribute('aria-valuetext', Math.round(now) + ' pixels, ' + DEVICES[deviceAt(now)].name.toLowerCase());
  });
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    from.current = { x: e.clientX, width: begin() };
  };
  // Both sides move, so the hand stays on the one it has.
  const move = (e: PointerEvent) => { if (from.current) pull(from.current.width + 2 * side * (e.clientX - from.current.x)); };
  const up = () => { if (from.current) { from.current = null; end(); } };
  const keys = (e: KeyboardEvent) => {
    const now = page.get();
    const to = { ArrowLeft: now - 40, ArrowDown: now - 40, ArrowRight: now + 40, ArrowUp: now + 40, Home: PHONE.width, End: COMPUTER }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    go(to);
  };
  return (
    <div
      ref={el} data-pulled={pulled} className={'hand ' + (side > 0 ? 'left-full' : 'right-full')}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onLostPointerCapture={up}
      onDoubleClick={() => go(deviceAt(page.get()) === 2 ? COMPUTER : PHONE.width)}
      {...(side > 0 ? { role: 'slider', tabIndex: 0, onKeyDown: keys, 'aria-label': 'Width of the screen', 'aria-valuemin': PHONE.width, 'aria-valuemax': COMPUTER, 'aria-valuenow': first } : { 'aria-hidden': true })}
    />
  );
}
