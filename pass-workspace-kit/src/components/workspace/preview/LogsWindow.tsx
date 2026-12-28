'use client';
import { Fragment, useLayoutEffect, useRef, type CSSProperties } from 'react';
import { ui } from '@/lib/store';
import { useView } from '@/lib/view';
import { logsView, type LogRowVM } from '@/lib/view/logs';
import { Fold, Lines } from '../Fold';
import { useAdded } from '../Grow';
import { Check, Search, Warn } from '../icons';
import { Empty } from './Empty';
import { Out, QUIET, Reveal, REVEALED } from './WindowParts';

/** In a narrow container only the time and the message stay. */
const COLS = 'grid gap-x-[16px] grid-cols-[60px_minmax(0,1fr)] @min-[560px]:grid-cols-[60px_72px_minmax(0,1fr)]';

/** So near the end counts as being there. */
const NEAR = 24;
const seg = (on: boolean) => 'ease flex-none h-[28px] px-[10px] rounded-[7px] border-0 text-[13px] whitespace-nowrap ' + (on ? 'bg-surface-2 text-text' : 'bg-transparent text-muted hover:text-text');

/** The log of the open request, or of everything in the chat. */
export function LogsWindow() {
  const v = useView(logsView);
  const added = useAdded(v.rows.map((r) => r.key));

  // The newest line stays in view, unless somebody has scrolled up to read or has opened a line.
  const list = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const lastKey = v.rows[v.rows.length - 1]?.key;
  useLayoutEffect(() => { atEnd.current = true; }, [v.asked]);
  useLayoutEffect(() => {
    const el = list.current;
    if (el && atEnd.current && !v.reading) el.scrollTop = el.scrollHeight;
  }, [v.asked, lastKey, v.rows.length, v.reading]);

  return (
    <div className="@container relative h-full flex flex-col">
      {/* It has the whole window, so its sign is where the other windows have theirs. The line of filters lies on it. */}
      {!v.rows.length && (v.empty
        ? <Empty picture="logs" title="No logs yet">Send a request first</Empty>
        : <Empty picture="logs" title="No lines match" action={<button onClick={ui.clearLogFilters} className={QUIET}>Clear filters</button>}>Try another word</Empty>)}
      <div className="relative flex-none p-[12px] pr-[56px] @min-[540px]/dock:pl-[20px] border-b border-line-soft flex flex-wrap items-center gap-x-[16px] gap-y-[8px]">
        <label className="h-[32px] flex-1 min-w-[150px] px-[10px] rounded-[8px] bg-surface shadow-[inset_0_0_0_1px_var(--line-soft)] focus-within:shadow-[inset_0_0_0_1px_#5a5a5a] flex items-center gap-[8px]">
          <Search size={14} stroke="var(--subtle)" className="flex-none" />
          <input
            aria-label="Search logs" value={v.q} onChange={(e) => ui.filterLogs({ logQ: e.target.value })} placeholder="Search"
            className="flex-1 min-w-0 h-[30px] border-0 bg-transparent outline-none text-text text-[13px]"
          />
        </label>
        {v.sources.length > 2 && (
          <div role="group" aria-label="Source" className="max-w-full overflow-x-auto flex gap-[2px]">
            {v.sources.map((x) => <button key={x.key} onClick={() => ui.filterLogs({ logSrc: x.key })} aria-pressed={x.on} className={seg(x.on)}>{x.label}</button>)}
          </div>
        )}
        {(v.troubles || v.warn) && (
          <button onClick={() => ui.filterLogs({ logWarn: !v.warn })} aria-pressed={v.warn} title="Warnings and errors only" className={seg(v.warn) + ' flex items-center gap-[6px]'}>
            <Warn size={13} className="text-warn" />{v.troubles || 'Problems'}
          </button>
        )}
        {(v.more || v.all) && (
          <div role="group" aria-label="Requests" className="flex-none flex gap-[2px]">
            <button onClick={() => ui.filterLogs({ logAll: false })} aria-pressed={!v.all} className={seg(!v.all)}>This request</button>
            <button onClick={() => ui.filterLogs({ logAll: true })} aria-pressed={v.all} className={seg(v.all)}>All logs</button>
          </div>
        )}
      </div>
      {v.rows.length > 0 && <div
        ref={list} onScroll={(e) => { const el = e.currentTarget; atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR; }}
        className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain pb-[16px] flex flex-col"
      >
        {v.rows.map((r, i) => (
          <Reveal key={r.key} i={added(r.key) ? -1 : i - Math.max(0, v.rows.length - REVEALED)}><LogRow r={r} /></Reveal>
        ))}
      </div>}
    </div>
  );
}

const TONE = { bright: 'text-text', dark: 'text-[#6b6b6b]' };
/** The only color here is that of trouble: so it is seen from afar. */
const COLOR = { info: undefined, warn: 'var(--warn)', error: '#ff8589' };
const BACK = { info: undefined, warn: 'rgba(245,166,35,0.09)', error: 'rgba(229,72,77,0.14)' };

/** One line. Who says it stands only where the speaker changes, and a level only where something is wrong. */
function LogRow({ r }: { r: LogRowVM }) {
  if (r.isGroup) {
    return (
      <div className={COLS + ' px-[12px] @min-[540px]/dock:px-[20px] pt-[20px] pb-[8px] items-baseline'}>
        <span className="mono text-[12px] text-subtle">{r.when.slice(0, 5)}</span>
        <h3 className="@min-[560px]:col-span-2 truncate text-[14px] leading-[20px] font-medium">{r.text}</h3>
      </div>
    );
  }
  return (
    <div className="rise">
      <button
        onClick={() => ui.toggleLogOpen(r.id)} aria-expanded={r.open}
        className={'lrow w-full min-h-[28px] py-[4px] px-[12px] @min-[540px]/dock:px-[20px] border-0 items-baseline text-left text-[13px] leading-[20px] ' + COLS}
        style={{ '--row': BACK[r.lvl] } as CSSProperties}
      >
        <span className="mono text-[12px] text-subtle">{r.when}</span>
        <span className="hidden @min-[560px]:inline truncate text-text-2">{r.who}</span>
        <span className={'min-w-0 ' + (r.done ? 'text-text' : 'text-muted')} style={{ color: COLOR[r.lvl] }}><Lines open={r.open} lines={1}>
          {r.lvl !== 'info' && <><Warn size={13} className="inline-block mr-[6px] -mt-[2px] align-middle" /><span className="sr-only">{r.lvl === 'warn' ? 'Warning: ' : 'Error: '}</span></>}
          {r.done && <Check size={13} sw={2.6} stroke="none" className="inline-block mr-[6px] -mt-[2px] align-middle" style={{ stroke: 'var(--muted)' }} />}
          {r.parts.map((p, i) => <span key={i} className={p.tone && TONE[p.tone]}>{p.text}</span>)}
        </Lines></span>
      </button>
      <Fold open={r.open} lazy>
        <div className={'px-[12px] @min-[540px]/dock:px-[20px] pt-[4px] pb-[12px] ' + COLS}>
          <dl className="m-0 col-start-2 @min-[560px]:col-start-3 pl-[12px] border-l-2 border-line grid grid-cols-[64px_minmax(0,1fr)] gap-x-[12px] gap-y-[4px] text-[12px] leading-[20px]">
            {r.details.map((dt) => (
              <Fragment key={dt.k}>
                <dt className="text-subtle">{dt.k}</dt>
                <dd className="mono m-0 min-w-0 text-text-2 [overflow-wrap:anywhere]">{dt.href ? <Out href={dt.href}>{dt.v.replace(/^https?:\/\//, '')}</Out> : dt.v}</dd>
              </Fragment>
            ))}
          </dl>
        </div>
      </Fold>
    </div>
  );
}
