'use client';
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, useTransform } from 'motion/react';
import { ENGINE } from '@/lib/config';
import type { Panel } from '@/lib/engine/types';
import { useNow } from '@/lib/now';
import { ui, useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { elapsed } from '@/lib/view/activity';
import { dockView, type Cell, type CellState } from '@/lib/view/dock';
import { Chevron, Close, Dock as Screen, Globe, Lines, Pencil, Spinner, Tag, Terminal } from '../icons';
import { Swap } from '../Swap';
import { AgentWindow } from './AgentWindow';
import { BlockLight } from './Blocks';
import { ChangesWindow } from './ChangesWindow';
import { DeploysWindow } from './DeploysWindow';
import { GeoWindow } from './GeoWindow';
import { LogsWindow } from './LogsWindow';
import { PreviewWindow } from './PreviewWindow';

const SPRING = { type: 'spring', stiffness: 240, damping: 30, mass: 0.8 } as const;
/** The bar, and its distance from the edges of the panel: closed, and as a window. */
const BAR = 64;
const REST = 16;
const OPEN = 10;
const GROWS = REST - OPEN;
/** What the bar takes from the bottom of the panel, with the gap above it. */
export const DOCK_ROOM = REST + BAR + 12;

const WINDOW: Record<Panel, ReactNode> = {
  agent: <AgentWindow />, changes: <ChangesWindow />, preview: <PreviewWindow />, deploys: <DeploysWindow />, logs: <LogsWindow />, geo: <GeoWindow />,
};
const ICON: Record<Panel, typeof Lines> = { agent: Terminal, changes: Pencil, preview: Screen, deploys: Tag, logs: Lines, geo: Globe };

/**
 * From which width of the panel a cell shows its name, its state and the long names, and how wide each one is: in the
 * share of what it needs, measured in the real font. The demo has a cell less.
 */
const FIT = ENGINE === 'api' ? {
  state: '@min-[584px]/dock:flex', long: 'hidden @min-[640px]/dock:inline', short: '@min-[640px]/dock:hidden', caption: 'hidden @min-[335px]/dock:block',
  row: 'gap-[4px] @min-[584px]/dock:gap-[6px] grid-cols-6 @min-[540px]/dock:grid-cols-[71fr_89fr_84fr_85fr_64fr_61fr] @min-[584px]/dock:grid-cols-[71fr_89fr_84fr_98fr_68fr_90fr] @min-[640px]/dock:grid-cols-[71fr_89fr_84fr_117fr_68fr_90fr] @min-[700px]/dock:grid-cols-[89fr_107fr_102fr_135fr_82fr_90fr]',
} : {
  state: '@min-[575px]/dock:flex', long: '', short: 'hidden', caption: '',
  row: 'gap-[4px] @min-[575px]/dock:gap-[6px] grid-cols-5 @min-[540px]/dock:grid-cols-[1.2fr_0.95fr_0.95fr_1.25fr_0.8fr]',
};

const DOT: Record<CellState, string> = {
  idle: '#4a4a4a', run: 'var(--accent)', stream: 'var(--accent)', you: 'var(--accent)', ok: 'var(--ok)', warn: 'var(--warn)', bad: 'var(--danger)',
};
const TEXT: Partial<Record<CellState, string>> = { run: 'var(--text)', you: 'var(--text)', warn: 'var(--warn)', bad: '#ff8589' };

function Dot({ state }: { state: CellState }) {
  return (
    <span
      className={'ease block w-[7px] h-[7px] rounded-full' + (state === 'stream' || state === 'run' ? ' pulse' : '')}
      style={{ background: DOT[state], boxShadow: state === 'you' ? '0 0 0 3px rgba(255,255,255,0.14)' : '0 0 0 0 transparent' }}
    />
  );
}

/** The dot turns into the spinner and back in the same place. */
function Sign({ state }: { state: CellState }) {
  const run = state === 'run';
  return (
    <span className="w-[12px] h-[12px] flex-none grid place-items-center">
      <span className="step-icon col-start-1 row-start-1" data-on={!run}><Dot state={state} /></span>
      <span className="step-icon col-start-1 row-start-1 grid" data-on={run}><Spinner size={12} /></span>
    </span>
  );
}

function CellButton({ cell, open, bind }: { cell: Cell; open: boolean; bind: (el: HTMLButtonElement | null) => void }) {
  const { state, value, clock } = cell;
  const now = useNow(!!clock);
  const time = clock ? ' · ' + elapsed(clock, now) : '';
  const Icon = ICON[cell.key];
  return (
    <button
      ref={bind} onClick={() => ui.togglePanel(cell.key)} aria-expanded={open} aria-controls="dock-window"
      aria-label={cell.label + ': ' + value} title={cell.label + ': ' + value + time} data-active={cell.active}
      className="dock-cell h-[48px] min-w-0 px-0 @min-[540px]/dock:px-[7px] rounded-[9px] text-left"
    >
      {/* The state line goes first when it gets tight, then the names move under icons. */}
      <span className="hidden @min-[540px]/dock:block">
        <span className="flex items-center gap-[6px] text-[13px] leading-[18px] font-medium"><Sign state={state} /><span className="min-w-0 truncate"><span className={FIT.long}>{cell.label}</span><span className={FIT.short}>{cell.short}</span></span><span className="dock-chevron hidden @min-[700px]/dock:block ml-auto"><Chevron size={12} sw={2.2} /></span></span>
        <span className={'ease hidden min-w-0 mt-[2px] pl-[2px] text-[12px] leading-[16px] whitespace-nowrap ' + FIT.state} style={{ color: TEXT[state] ?? 'var(--muted)' }}>
          <Swap text={value} className="swap-line" />
          {time && <span className="flex-none whitespace-pre tabular-nums">{time}</span>}
        </span>
      </span>
      <span className="@min-[540px]/dock:hidden flex flex-col items-center gap-[4px] text-[10px] @min-[380px]/dock:text-[11px] leading-[14px]">
        <span className="relative"><Icon size={17} sw={1.8} /><span className="absolute -top-[3px] -right-[8px]"><Dot state={state} /></span></span>
        <span className={'max-w-full truncate ' + FIT.caption}>{cell.short}</span>
      </span>
    </button>
  );
}

/**
 * The bar under the preview. A cell opens its window: it grows up over the preview, while the buttons stay where they
 * are. What is inside has its final size from the start, so nothing is laid out anew on the way. The panel around it is
 * the size container `dock`.
 */
export function DockBar() {
  const panel = useWorkspace((s) => s.panel);
  const cells = useView(dockView);
  const still = useReducedMotion();
  const open = panel !== null;
  const [last, setLast] = useState(panel); // the title stays while the window closes
  if (panel && panel !== last) setLast(panel);
  const title = cells.find((c) => c.key === last)?.label ?? '';

  // One number drives it all: a press on the way turns it back from where it is, at the speed it has.
  const at = useMotionValue(0);
  useEffect(() => {
    if (still) at.jump(open ? 1 : 0);
    else animate(at, open ? 1 : 0, SPRING);
  }, [at, open, still]);
  const inset = useTransform(at, (v) => REST + (OPEN - REST) * v);
  const height = useTransform(at, (v) => `calc(${BAR * (1 - v)}px + (100% - ${2 * OPEN}px) * ${v})`);
  /** The part of the box under the buttons. They lie on it, but are not in it: so they do not move by a hair. */
  const foot = useTransform(at, (v) => BAR - 2 + GROWS * v);

  const box = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const buttons = useRef<Partial<Record<Panel, HTMLButtonElement | null>>>({});
  const before = useRef<Panel | null>(null);
  useLayoutEffect(() => {
    const was = before.current;
    before.current = panel;
    const a = document.activeElement;
    const inside = !!box.current?.contains(a);
    if (panel && panel !== was && (!was || !inside)) body.current?.focus({ preventScroll: true });
    // Whoever has gone on to something else keeps the focus there.
    if (!panel && was && (inside || !a || a === document.body)) buttons.current[was]?.focus({ preventScroll: true });
  }, [panel]);

  return (
    <div ref={box} className="contents">
      <BlockLight />
      <motion.div
        data-open={open}
        className="dock absolute overflow-clip rounded-[14px] border border-line bg-surface"
        style={{ left: inset, right: inset, bottom: inset, height }}
      >
        <div
          ref={body} id="dock-window" role="region" aria-label={title || 'Details'} tabIndex={-1} inert={!open}
          className="absolute top-0 left-0 bg-bg outline-none flex flex-col"
          style={{ width: `calc(100cqw - ${2 * OPEN + 2}px)`, height: 'var(--window)', '--window': `calc(100cqh - ${2 * OPEN + BAR + GROWS}px)` } as CSSProperties}
        >
          <div className="flex-1 min-h-0 relative">
            <AnimatePresence initial={false}>
              {panel && (
                <motion.div key={panel} className="absolute inset-0 bg-bg" initial={{ opacity: 1 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: still ? 0 : 0.16 }}>
                  {WINDOW[panel]}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          <button onClick={ui.closePanel} aria-label="Close" title="Close" className={'dock-close ease absolute top-[12px] right-[12px] w-[32px] h-[32px] rounded-[9px] border text-muted grid place-items-center ' + (last === 'geo' ? 'translate-x-[-7px] translate-y-[10px] border-transparent bg-transparent' : 'border-line-soft bg-surface')}>
            <Close size={15} />
          </button>
        </div>
        <motion.div className="absolute inset-x-0 bottom-0 bg-surface" style={{ height: foot }}>
          <div className="dock-line h-px bg-line-soft" data-open={open} />
        </motion.div>
      </motion.div>
      <div
        role="group" aria-label="Status" style={{ left: REST, right: REST, bottom: REST, height: BAR }}
        className={'dock-row absolute p-[8px] grid ' + FIT.row}
      >
        {cells.map((c) => <CellButton key={c.key} cell={c} open={panel === c.key} bind={(el) => { buttons.current[c.key] = el; }} />)}
      </div>
    </div>
  );
}
