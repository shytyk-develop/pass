'use client';
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { LOGO_BACK, LOGO_FRONT, LogoGradients, LOGO_VIEW_BOX, SPLASH_TARGET } from './icons';

/** Size of the logo on the splash. */
const SIZE = 96;

/**
 * Covers the page while it loads. The page mounts underneath, so it can be used the moment the logo leaves.
 * The logo is assembled once (see “Splash” in globals.css), waits for as long as something is `busy`, and then
 * flies to the place of the logo on the page: the one marked with `splashTarget`.
 */
export function Splash({ busy }: { busy: boolean }) {
  const [open, setOpen] = useState(true);
  if (busy && !open) setOpen(true); // “Try again” on the error screen
  const close = useCallback(() => setOpen(false), []);
  return open ? <SplashScreen busy={busy} onClosed={close} /> : null;
}

function SplashScreen({ busy, onClosed }: { busy: boolean; onClosed: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const [assembled, setAssembled] = useState(false);
  const leaving = assembled && !busy;

  // The animation starts with the server's HTML and may end before React is here, so an animationend event
  // could be missed. With reduced motion there is nothing to wait for.
  useEffect(() => {
    let live = true;
    const intro = (root.current?.getAnimations({ subtree: true }) ?? [])
      .filter((a) => a instanceof CSSAnimation && a.animationName.startsWith('logo-in'));
    void Promise.allSettled(intro.map((a) => a.finished)).then(() => { if (live) setAssembled(true); });
    return () => { live = false; };
  }, []);

  // A layout effect: its cleanup shows the page's own logo in the same frame in which the splash is removed.
  useLayoutEffect(() => {
    if (!leaving || !root.current) return;
    return leave(root.current, onClosed);
  }, [leaving, onClosed]);

  const id = useId();
  return (
    <div ref={root} className={`fixed inset-0 z-50 text-muted font-sans text-[14px] leading-[21px] antialiased grid place-items-center ${leaving ? 'pointer-events-none' : ''}`}>
      <div data-part="page" className="absolute inset-0 bg-bg">
        {/* Seen only when the wait is long, e.g. while the API is waking up. */}
        <p role="status" className="splash-note absolute inset-x-0 top-1/2 mt-[76px] text-center">Connecting to Pass…</p>
      </div>
      <div data-part="logo" className="relative" aria-hidden="true">
        <div className="logo-view">
          <div data-part="piece" className="logo-stage relative" style={{ width: SIZE, height: SIZE }}>
            <div className="logo-halo absolute -inset-[90px] rounded-full" />
            <svg data-part="piece" className="logo-back absolute inset-0 overflow-visible" width={SIZE} height={SIZE} viewBox={LOGO_VIEW_BOX}>
              <defs>
                <LogoGradients id={id} />
                {/* Everything runs the way the light does: from the upper gap between the parts to the lower one. */}
                <linearGradient id={id + 'edge'} gradientUnits="userSpaceOnUse" x1="1019" y1="387" x2="885" y2="473">
                  <stop offset="0" stopColor="#fff" /><stop offset="1" stopColor="#fff" stopOpacity="0" />
                </linearGradient>
                <linearGradient id={id + 'dark'} gradientUnits="userSpaceOnUse" x1="1103" y1="333" x2="885" y2="473">
                  <stop offset="0" stopColor="#0a0a0a" stopOpacity="0" /><stop offset="1" stopColor="#0a0a0a" stopOpacity="0.72" />
                </linearGradient>
                <linearGradient id={id + 'pass'} gradientUnits="userSpaceOnUse" x1="1322" y1="193" x2="885" y2="473">
                  <stop offset="0" stopColor="#0a0a0a" stopOpacity="0" /><stop offset="0.5" stopColor="#0a0a0a" stopOpacity="0.5" /><stop offset="1" stopColor="#0a0a0a" stopOpacity="0" />
                </linearGradient>
                <clipPath id={id + 'ca'}><path d={LOGO_BACK} /></clipPath>
                <clipPath id={id + 'cb'}><path d={LOGO_FRONT} /></clipPath>
                <mask id={id + 'm'} maskUnits="userSpaceOnUse" x="355" y="332" width="542" height="542">
                  <rect className="logo-fill" {...AREA} fill={`url(#${id}edge)`} />
                </mask>
              </defs>
              <Part id={id} name="a" shape={LOGO_BACK} edges={BACK_EDGES} masked={!assembled} />
            </svg>
            <svg data-part="piece" className="logo-front absolute inset-0 overflow-visible" width={SIZE} height={SIZE} viewBox={LOGO_VIEW_BOX}>
              <Part id={id} name="b" shape={LOGO_FRONT} edges={FRONT_EDGES} masked={!assembled} />
            </svg>
          </div>
        </div>
      </div>
    </div>
  );
}

/** Larger than the logo wherever the light on it has moved to. */
const AREA = { x: -1400, y: -1400, width: 4600, height: 4600 };

/** The outlines of LOGO_BACK and LOGO_FRONT, each as two lines from the upper gap to the lower one. */
const BACK_EDGES = [
  'M885 473Q882 468 875 464L643 336Q628 328 613 337L386 460Q367 470 367 491L367 711Q367 732 386 743L524 819',
  'M885 473L781 525Q768 532 755 525L643 463Q628 455 613 463L514 517Q498 526 498 545L498 660Q498 677 512 684L524 690L524 819',
];
const FRONT_EDGES = [
  'M885 498L885 713Q885 735 867 745L650 868Q632 878 614 868L550 834',
  'M885 498L652 614Q636 622 636 640L636 735Q636 753 617 745L550 707L550 834',
];

/** One part of the logo: metal with light on it, and the lines that draw its outline. */
function Part({ id, name, shape, edges, masked }: { id: string; name: 'a' | 'b'; shape: string; edges: string[]; masked: boolean }) {
  return (
    <>
      {/* The mask is dropped once the metal is in place: edges are cleaner without it. */}
      <g mask={masked ? `url(#${id}m)` : undefined}>
        <path d={shape} fill={`url(#${id}${name})`} />
        <g clipPath={`url(#${id}c${name})`}>
          <rect data-part="shade" className="logo-light" {...AREA} fill={`url(#${id}dark)`} />
          <rect data-part="shade" className="logo-shadow" {...AREA} fill={`url(#${id}pass)`} />
        </g>
      </g>
      {edges.map((d) => <path key={d} className="logo-line" d={d} pathLength={1} fill="none" stroke="#fff" strokeWidth="7" />)}
    </>
  );
}

/**
 * Flies the logo to its place on the page and uncovers the page. Returns the cleanup.
 * The way is a straight line on every screen: to the top left corner in the workspace, to the top of the card on the
 * sign-in and error screens. The logo is whole and still before it sets off, and the page appears towards the landing,
 * so nothing else moves during the flight and the logo does not cross text.
 */
function leave(root: HTMLElement, onClosed: () => void) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const id = setTimeout(onClosed);
    return () => clearTimeout(id);
  }
  const running: Animation[] = [];
  const play = (el: Element, frames: Keyframe[], timing: KeyframeAnimationOptions) =>
    running.push(el.animate(frames, { fill: 'both', ...timing }));
  const parts = (name: string) => [...root.querySelectorAll(`[data-part="${name}"]`)];

  // The wait can end at any moment: first close the logo from wherever its parts are now.
  const pieces = parts('piece').map((el) => ({ el, from: getComputedStyle(el).transform }));
  const whole = pieces.every(({ from }) => from === 'none' || new DOMMatrix(from).isIdentity);
  const delay = whole ? 60 : 280;
  for (const { el, from } of pieces) play(el, [{ transform: from }, { transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.3,0,.2,1)' });
  for (const el of parts('shade')) play(el, [{ opacity: getComputedStyle(el).opacity }, { opacity: 0 }], { duration: 260, easing: 'ease-out' });

  const [page] = parts('page'), [logo] = parts('logo');
  const target = document.querySelector<SVGElement>(`[${SPLASH_TARGET}]`);
  const to = target && restingRect(target);
  let duration = 320;
  if (target && to?.width) {
    const from = logo.getBoundingClientRect();
    const dx = to.x + to.width / 2 - (from.x + from.width / 2);
    const dy = to.y + to.height / 2 - (from.y + from.height / 2);
    duration = Math.min(680, 440 + Math.hypot(dx, dy) * 0.28); // a longer way takes a little longer
    target.style.visibility = 'hidden'; // there is one logo, and it is in flight
    // One animation for both axes and the size: that is what keeps the line straight.
    play(logo, [{ transform: 'none' }, { transform: `translate(${dx}px, ${dy}px) scale(${to.width / from.width})` }], { delay, duration, easing: 'cubic-bezier(.5,0,.2,1)' });
  } else {
    play(logo, [{ transform: 'none', opacity: 1 }, { transform: 'scale(.92)', opacity: 0 }], { delay, duration, easing: 'ease-in-out' });
  }
  play(page, [{ opacity: 1 }, { opacity: 0 }], { delay: delay + duration * 0.35, duration: duration * 0.55, easing: 'ease-in-out' });
  // Rejected only by the cancel below.
  Promise.all(running.map((a) => a.finished)).then(onClosed, () => {});
  return () => {
    running.forEach((a) => a.cancel());
    if (target) target.style.visibility = '';
  };
}

/** Where the element will be once the card it sits in has finished its entrance (.rise). */
function restingRect(el: Element) {
  const entrance = el.closest('.rise')?.getAnimations() ?? [];
  const times = entrance.map((a) => a.currentTime);
  entrance.forEach((a) => { a.currentTime = a.effect?.getComputedTiming().endTime ?? 0; });
  const rect = el.getBoundingClientRect();
  entrance.forEach((a, i) => { a.currentTime = times[i]; });
  return rect;
}
