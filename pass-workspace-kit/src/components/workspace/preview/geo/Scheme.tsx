'use client';
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { animate, useReducedMotion } from 'motion/react';
import { LOGO_BACK, LOGO_FRONT } from '@/lib/logo-shape';
import { screen, useScreen } from '@/lib/geo-screen';
import { usePlay } from '@/lib/play';
import type { Act } from '@/lib/view/acts';
import type { SchemeVM } from '@/lib/view/geo';
import { AgentMark } from '../../icons';
import { NAMED } from './Competitors';
import { HEIGHT, LOGO_MIDDLE, MIDDLE, shape, TO_NAME } from './scheme-shape';

/** Its outline, so that no line is seen through its middle. */
const HULL = 'M626 329 885 470V738L626 877 367 738V470Z';
const DIM = '#363636', KNOWN = '#626262', LIT = '#d4d4d4', AWAY = '#1c1c1c';
/** The two faces of the logo and its outline, from the bottom to the top: a little light falls on them from above. */
const FACES = { back: ['#0b0b0b', '#1f1f1f'], front: ['#101010', '#2b2b2b'], edge: ['#6a6a6a', '#fff'] } as const;
/** The same light on the lines: so much of their colour is left at the very bottom. */
const LOW = 0.45;
/** The lines from above and from below come out of nothing: so far from the edge they are whole. */
const FADE = 56;
const DOTS = '1.5 5.5';
/** Each of these lights is something that has happened: a page was read, a question was asked, an answer came in. `at`: which line. */
type Pulse = { id: number; way: 'up' | 'down' | 'source' | 'out' | 'in'; at: number; own?: boolean; wait?: number };
const LASTS: Record<Pulse['way'], number> = { up: 0.8, down: 0.6, source: 0.45, out: 0.45, in: 0.6 };
/** Three copies on top of each other: a long faint one, and a short bright one at its head. */
const TAIL = [[34, 0.16], [18, 0.4], [6, 1]] as const;
/** More than this at once is only noise. */
const MOST = 16;

function Light({ d, lasts, color = '#fff', wait = 0, back = false, loop = false, done }: { d: string; lasts: number; color?: string; wait?: number; back?: boolean; /** Again and again, at an even pace. */ loop?: boolean; done?: () => void }) {
  const lines = useRef<(SVGPathElement | null)[]>([]);
  const over = useRef(done);
  useEffect(() => {
    // Straight to the lines: the window is not drawn anew for it.
    const run = animate(0, 100 + TAIL[0][0], {
      duration: lasts, delay: wait, ease: loop ? 'linear' : 'easeInOut', repeat: loop ? Infinity : 0,
      onUpdate: (head) => TAIL.forEach(([long], i) => lines.current[i]?.setAttribute('stroke-dashoffset', String(back ? head - 100 : long - head))),
      onComplete: () => over.current?.(),
    });
    return () => run.stop();
  }, [lasts, wait, back, loop]);
  return TAIL.map(([long, opacity], i) => (
    <path key={long} ref={(el) => { lines.current[i] = el; }} d={d} pathLength={100} stroke={color} strokeOpacity={opacity} strokeWidth={1.75} strokeDasharray={long + ' 400'} strokeDashoffset={back ? -100 : long} />
  ));
}

/** Which line on the right a site has right now. The leaders come first, then all others together. */
function lineOf(host: string, v: SchemeVM): number {
  const at = v.named.findIndex((n) => n.host === host);
  return at < v.leaders ? at : v.leaders;
}
const linesOnRight = (v: SchemeVM) => v.leaders + (v.rest ? 1 : 0) + 1;

/** What a line of the log looks like in the drawing. Not all of them are in it: the files of the code have no line. */
function lightsOf(act: Act, v: SchemeVM): Omit<Pulse, 'id'>[] {
  const to = [...new Set(act.hosts?.map((host) => lineOf(host, v)))].filter((at) => at >= 0);
  switch (act.verb) {
    case 'Opened': return v.ofPages ? [{ way: 'up', at: Math.min(v.pages.length - 1, Math.floor((act.at * v.pages.length) / v.ofPages)) }] : [];
    case 'Asked': return [
      { way: 'down', at: act.at }, { way: 'source', at: v.sources.findIndex((x) => x.id === act.source) },
      ...to.map((at) => ({ way: 'out' as const, at, wait: 0.3 })), ...(act.named ? [{ way: 'out' as const, at: linesOnRight(v) - 1, own: true, wait: 0.3 }] : []),
    ];
    case 'Compared': return to.map((at) => ({ way: 'in', at }));
    default: return [];
  }
}

/** The lights of what is being told right now. */
function useLights(acts: Act[], v: SchemeVM) {
  const [lights, setLights] = useState<Pulse[]>([]);
  const latest = useRef({ acts, v });
  useLayoutEffect(() => { latest.current = { acts, v }; });
  const id = useRef(0);
  const add = useCallback((more: Omit<Pulse, 'id'>[]) => setLights((some) => [...some, ...more.map((x) => ({ ...x, id: ++id.current }))].slice(-MOST)), []);
  useEffect(() => {
    return usePlay.subscribe((now, was) => {
      if (now.key !== was.key || now.shown !== was.shown + 1) return;
      // The window has the line only after this.
      requestAnimationFrame(() => {
        const { acts: all, v: view } = latest.current;
        const act = all[now.shown - 1];
        if (!act) return;
        add(lightsOf(act, view));
      });
    });
  }, [add]);
  return { lights, end: (id: number) => setLights((some) => some.filter((x) => x.id !== id)) };
}

/** How an audit goes, and what has come of it: as many lines as there are pages, questions, sources and sites. All of
 *  it is in the text below too, so a screen reader passes the drawing by. */
export function Scheme({ v, acts }: { v: SchemeVM; acts: Act[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(758);
  useLayoutEffect(() => {
    const node = box.current;
    if (!node) return;
    let timer: ReturnType<typeof setTimeout>;
    // Everything keeps to the edge that somebody is pulling. Only what the audit moves takes its time.
    const measure = () => {
      if (!node.clientWidth) return;
      node.dataset.sized = '';
      clearTimeout(timer);
      timer = setTimeout(() => delete node.dataset.sized, 120);
      setWidth(node.clientWidth);
    };
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(node);
    return () => { clearTimeout(timer); seen.disconnect(); };
  }, []);
  const still = useReducedMotion();
  const face = useId();
  const { lights, end } = useLights(acts, v);

  const lines = linesOnRight(v), pages = v.pages.length;
  const g = shape(width, v.sources.length, lines, v.names);
  // Only the drawing follows the pointer, not the whole window.
  const about = useScreen((s) => s.hot ?? s.item);
  const hot = useMemo(() => (about === null ? null : v.way(about)), [v, about]);
  const others = Math.max(0, v.named.length - v.leaders);
  // Always in the same order: an element that is moved in the page loses its transition.
  const sites = useMemo(() => v.named.map((n, at) => ({ ...n, at })).sort((a, b) => (a.host < b.host ? -1 : 1)), [v.named]);
  const pathOf = (p: Pulse): string | undefined => (p.way === 'up' ? g.bottom(pages, p.at) : p.way === 'down' ? g.top(v.questions, p.at) : (p.way === 'source' ? g.left : g.right)[p.at]?.d);
  const label = v.at !== null ? g.left[v.at]?.y ?? MIDDLE : MIDDLE;
  const at = (line: number) => `translate(${g.number}px,${g.right[line].y - 10}px)`;
  const isLit = (line: number) => !!hot && (line === lines - 1 ? hot.own : line === v.leaders ? hot.rest : hot.hosts.includes(v.named[line]?.host));
  const text = (line: number) => (hot ? (isLit(line) ? '#fff' : 'var(--subtle)') : 'var(--text-2)');

  return (
    <div ref={box} className="geo-scheme relative overflow-hidden select-none text-[14px] leading-[20px]" style={{ height: HEIGHT }}>
      <div aria-hidden="true">
        <svg className="geo-svg absolute inset-0 block" width={width} height={HEIGHT} viewBox={`0 0 ${width} ${HEIGHT}`} fill="none" strokeWidth={1.25} style={{ opacity: v.idle ? 0.55 : 1 }}>
          <defs>
            <linearGradient id={face + 'light'} gradientUnits="userSpaceOnUse" x1={0} y1={HEIGHT} x2={0} y2={0}>
              <stop stopColor="#fff" stopOpacity={LOW} /><stop offset={1} stopColor="#fff" />
            </linearGradient>
            <mask id={face + 'lines'} maskUnits="userSpaceOnUse" x={0} y={0} width={width} height={HEIGHT}><rect width={width} height={HEIGHT} fill={`url(#${face}light)`} /></mask>
            <filter id={face + 'glow'} filterUnits="userSpaceOnUse" x={0} y={0} width={g.x} height={HEIGHT}>
              <feGaussianBlur in="SourceGraphic" stdDeviation={3.5} result="soft" />
              <feComponentTransfer in="soft" result="glow"><feFuncA type="linear" slope={1.8} /></feComponentTransfer>
              <feMerge><feMergeNode in="glow" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
            <linearGradient id={face + 'ends'} gradientUnits="userSpaceOnUse" x1={0} y1={0} x2={0} y2={HEIGHT}>
              <stop stopColor="#fff" stopOpacity={0} /><stop offset={FADE / HEIGHT} stopColor="#fff" /><stop offset={1 - FADE / HEIGHT} stopColor="#fff" /><stop offset={1} stopColor="#fff" stopOpacity={0} />
            </linearGradient>
            <mask id={face + 'fade'} maskUnits="userSpaceOnUse" x={0} y={0} width={width} height={HEIGHT}><rect width={width} height={HEIGHT} fill={`url(#${face}ends)`} /></mask>
          </defs>
          <g mask={`url(#${face}lines)`}>
            <g mask={`url(#${face}fade)`}>
              {Array.from({ length: v.questions }, (_, i) => <path key={'q' + i} className="geo-wire" d={g.top(v.questions, i)} stroke={v.question === i || hot?.questions.includes(i) ? '#fff' : hot ? AWAY : '#4a4a4a'} />)}
              {/* Read pages shine while the site is being read, and then make room for what comes next. */}
              {v.pages.map((read, i) => <path key={'p' + i} className="geo-wire" d={g.bottom(pages, i)} stroke={hot ? AWAY : `color-mix(in srgb, ${v.opening ? LIT : KNOWN} ${Math.round(read * 100)}%, ${DIM})`} />)}
            </g>
            {g.left.map((w, i) => {
              const { id, state } = v.sources[i];
              return <path key={id} d={w.d} stroke={state === 'lost' ? 'var(--warn)' : state === 'busy' ? KNOWN : DIM} strokeDasharray={state === 'lost' ? DOTS : undefined} strokeLinecap={state === 'lost' ? 'round' : undefined} />;
            })}
            {g.right.map((w, i) => {
              if (i === lines - 1) return <path key="own" d={w.d} stroke={v.own ? (hot && !hot.own ? AWAY : 'var(--ok)') : hot ? AWAY : KNOWN} strokeDasharray={v.own ? undefined : DOTS} strokeLinecap={v.own ? undefined : 'round'} />;
              return <path key={i} className="geo-wire" d={w.d} stroke={i >= v.named.length ? DIM : hot ? (isLit(i) ? LIT : AWAY) : KNOWN} />;
            })}
          </g>
          {/* A model is at work: a light runs to the logo until its answer is there. */}
          {!still && v.asking && <g filter={`url(#${face}glow)`}>{v.sources.map((x, i) => x.state === 'busy' && <Light key={x.id} d={g.left[i].d} lasts={1.3} loop />)}</g>}
          {!still && [true, false].map((upright) => (
            <g key={String(upright)} mask={upright ? `url(#${face}fade)` : undefined}>
              {lights.filter((p) => (p.way === 'up' || p.way === 'down') === upright).map((p) => {
                const d = pathOf(p);
                return d && <Light key={p.id} d={d} lasts={LASTS[p.way]} wait={p.wait} back={p.way === 'in'} color={p.own ? 'var(--ok)' : '#fff'} done={() => end(p.id)} />;
              })}
            </g>
          ))}
          <g className="geo-logo" style={{ transform: `translate(${g.x}px,${MIDDLE}px) scale(${g.scale}) translate(${-LOGO_MIDDLE.x}px,${-LOGO_MIDDLE.y}px)` }} strokeLinejoin="round">
            <defs>
              {Object.entries(FACES).map(([name, [low, high]]) => (
                <linearGradient key={name} id={face + name} gradientUnits="userSpaceOnUse" x1={0} y1={874} x2={0} y2={332}>
                  <stop stopColor={low} /><stop offset={1} stopColor={high} />
                </linearGradient>
              ))}
            </defs>
            <path d={HULL} fill="var(--bg)" stroke="none" />
            <g stroke={`url(#${face}edge)`} style={{ strokeOpacity: 0.35 + 0.65 * (v.idle ? 0 : v.progress) }}>
              <path d={LOGO_BACK} fill={`url(#${face}back)`} vectorEffect="non-scaling-stroke" />
              <path d={LOGO_FRONT} fill={`url(#${face}front)`} vectorEffect="non-scaling-stroke" />
            </g>
          </g>
        </svg>
        {!v.idle && g.label !== null && (
          <div className="geo-label absolute left-0 top-0" style={{ transform: `translate(calc(${g.label}px - 100%),${label - 10}px)` }}>
            <span key={v.tone + v.label} className="geo-in flex items-center gap-[10px] whitespace-nowrap" style={{ color: v.tone === 'lost' ? 'var(--warn)' : v.tone === 'busy' ? 'var(--text)' : 'var(--subtle)' }}>
              {v.at !== null && <AgentMark provider={v.sources[v.at].id} size={18} />}{v.label}
            </span>
          </div>
        )}
        {/* Who is no leader waits behind the line of the others, and comes up from there. */}
        {sites.map((s) => {
          const line = Math.min(s.at, v.leaders);
          return (
            <div key={s.host} className="geo-site absolute left-0 top-0 whitespace-nowrap" style={{ transform: at(line), opacity: line < v.leaders ? 1 : 0, color: text(line) }}>
              <span className="geo-in block">
                <span className="absolute font-medium tabular-nums">{s.count}</span>
                <span className="absolute overflow-hidden text-ellipsis" style={{ left: TO_NAME, maxWidth: g.room }}>{s.host}</span>
              </span>
            </div>
          );
        })}
        <div className="geo-site absolute left-0 top-0 whitespace-nowrap" style={{ transform: at(lines - 1), color: v.own ? 'var(--ok)' : hot || v.idle ? 'var(--subtle)' : 'var(--muted)' }}>
          {v.questions > 0 && <span className="geo-in absolute font-medium tabular-nums">{v.own}</span>}<span className="absolute" style={{ left: TO_NAME }}>your site</span>
        </div>
      </div>
      {others > 0 && (
        <button
          onClick={() => screen.show('competitors', null, NAMED)} disabled={!v.opens} aria-label={others + ' more sites named in the answers'}
          className="geo-in geo-text absolute border-0 bg-transparent p-0 rounded-[4px] whitespace-nowrap tabular-nums enabled:hover:!text-white" style={{ left: g.number + TO_NAME, top: g.right[v.leaders].y - 10, color: text(v.leaders) }}
        >
          <span className={v.opens ? 'geo-link' : ''}>{others} more</span>
        </button>
      )}
    </div>
  );
}
