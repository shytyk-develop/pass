'use client';
import { useState, type PointerEvent } from 'react';
import type { Bar } from '@/lib/view/path';

const SECOND = 1000, MINUTE = 60 * SECOND;
const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].map((s) => s * SECOND);
export const time = (ms: number) => { const s = Math.round(ms / SECOND); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const BAR = 'absolute inset-0 ';

/**
 * The run along the time it took. Whoever moves over it sees it as it was at that moment: what had been done, what was
 * going on and what was still to come.
 */
export function Timeline({ bars, now, broke, wide, color }: { bars: Bar[]; now: number; /** Of the agent's own work. */ color: string; /** The last part is where it went wrong. */ broke: boolean; /** The names are long ones. */ wide: boolean }) {
  const [seen, setSeen] = useState<number | null>(null); // a share of the whole
  const start = Math.min(...bars.map((b) => b.from));
  const total = Math.max(SECOND, ...bars.map((b) => (b.to ?? now) - start));
  const live = bars.some((b) => b.to === null);
  const step = STEPS.find((s) => total / s <= 5) ?? Math.ceil(total / 5 / MINUTE) * MINUTE;
  // The last mark needs room for its number.
  const marks = Array.from({ length: Math.floor((total * 0.97) / step) }, (_, i) => (i + 1) * step);
  const at = seen === null ? total : seen * total;
  const share = (ms: number) => (ms / total) * 100;

  const look = (e: PointerEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    setSeen(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)));
  };
  /** From its start to `end`, but always so long that one can see it. */
  const reach = (from: number, end: number) => `inset(0 min(${(100 - share(end)).toFixed(2)}%, calc(${(100 - share(from)).toFixed(2)}% - 4px)) 0 ${share(from).toFixed(2)}% round 4px)`;

  return (
    <div className="timeline relative rounded-[12px] border border-line-soft select-none" data-live={live && seen === null} data-wide={wide}>
      <div aria-hidden="true" className="h-[32px] border-b border-line-soft" />
      <ol aria-label="Where the time went" className="m-0 py-[8px] px-0 list-none">
        {bars.map((b, i) => {
          const from = b.from - start, end = Math.max(from, (b.to ?? now) - start);
          const begun = at >= from;
          const bad = broke && i === bars.length - 1;
          return (
            <li key={b.key} title={b.title} className="h-[36px] flex items-center text-[13px]">
              <span className={'w-[var(--names)] flex-none pl-[16px] pr-[12px] truncate ' + (!begun ? 'text-[#5f5f5f]' : b.lead ? 'text-text' : 'text-muted')}>{b.label}</span>
              <span className="relative flex-1 h-[8px]" aria-hidden="true">
                <span className={BAR + 'bg-[#1f1f1f]'} style={{ clipPath: reach(from, end) }} />
                {begun && <span className={BAR} style={{ clipPath: reach(from, Math.min(end, at)), background: bad ? 'var(--danger)' : b.lead ? color : '#6f6f6f' }} />}
              </span>
              <span className={'mono w-[var(--times)] flex-none pr-[16px] text-right text-[12px] tabular-nums ' + (bad ? 'text-[#ff8589]' : 'text-muted')}>{begun && time(Math.min(end, at) - from)}</span>
            </li>
          );
        })}
      </ol>
      <div
        aria-hidden="true" className="absolute inset-y-0 left-[var(--names)] right-[var(--times)] touch-pan-y"
        onPointerMove={look} onPointerDown={look} onPointerLeave={() => setSeen(null)} onPointerCancel={() => setSeen(null)}
      >
        {marks.map((m, i) => (
          <span key={m} className={'absolute inset-y-0 w-px pointer-events-none ' + (i % 2 ? '' : 'hidden @min-[480px]:block')} style={{ left: share(m) + '%' }}>
            <span className="absolute top-[32px] bottom-0 w-px bg-white/5" />
            <span className={'mono absolute top-[8px] -translate-x-1/2 text-[11px] leading-[16px] tabular-nums text-subtle ' + (seen !== null && Math.abs(share(m) - seen * 100) < 9 ? 'opacity-0' : '')}>{time(m)}</span>
          </span>
        ))}
        {seen !== null && (
          <span className="absolute inset-y-0 w-px pointer-events-none" style={{ left: seen * 100 + '%' }}>
            <span className="absolute top-[26px] bottom-0 w-px bg-text" />
            <span className="mono absolute top-[7px] -translate-x-1/2 h-[19px] px-[6px] rounded-[5px] bg-text text-bg text-[11px] leading-[19px] tabular-nums">{time(at)}</span>
          </span>
        )}
      </div>
    </div>
  );
}
