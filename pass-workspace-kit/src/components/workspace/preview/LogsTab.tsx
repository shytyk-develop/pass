import { Fragment } from 'react';
import { ui } from '@/lib/store';
import type { logsView, LogRowVM } from '@/lib/view/logs';
import { Close, Search, Warn } from '../icons';

type LogsVM = ReturnType<typeof logsView>;
const COLS = 'grid grid-cols-[112px_48px_80px_minmax(0,1fr)] gap-[12px]';

function Toolbar({ v }: { v: LogsVM }) {
  return (
    <div className="flex-none py-[10px] px-[12px] bg-surface border-b border-line-soft flex items-center gap-[8px] flex-wrap">
      <label className="h-[32px] flex-[1_1_180px] min-w-[140px] px-[10px] rounded-[8px] border border-line bg-bg flex items-center gap-[8px]">
        <Search size={13} stroke="#6b6b6b" />
        <input
          aria-label="Search logs" value={v.logQ} onChange={(e) => ui.setLogQ(e.target.value)} placeholder="Search logs"
          className="flex-1 min-w-0 h-[30px] border-0 bg-transparent outline-none text-text text-[13px]"
        />
      </label>
      <div role="group" aria-label="Source" className="flex p-[3px] rounded-[9px] bg-surface border border-line-soft">
        {v.logTabs.map((lt) => (
          <button
            key={lt.key} onClick={() => ui.pickLogSrc(lt.key)}
            className="ease h-[26px] px-[9px] rounded-[6px] border-0 text-[12px] flex items-center gap-[6px] whitespace-nowrap"
            style={{ background: lt.bg, color: lt.fg }}
          >
            {lt.dot && <span className="w-[6px] h-[6px] flex-none rounded-[2px]" style={{ background: lt.dot }} />}
            {lt.label}<span className="mono text-[11px]" style={{ color: lt.countFg }}>{lt.count}</span>
          </button>
        ))}
      </div>
      {v.logAgent.on && (
        <button onClick={ui.clearLogSrc} className="rise h-[28px] pl-[10px] pr-[8px] rounded-[999px] border border-line bg-surface-2 text-[12px] flex items-center gap-[6px] whitespace-nowrap">
          <span className="w-[7px] h-[7px] rounded-[2px]" style={{ background: v.logAgent.color }} />
          <span className="mono">{v.logAgent.name}</span>
          <Close size={12} stroke="#8f8f8f" ariaLabel="Show all agents" />
        </button>
      )}
      <button
        onClick={ui.toggleWarn} aria-pressed={v.warnPressed}
        className="ease h-[32px] px-[10px] rounded-[8px] border text-[12px] flex items-center gap-[6px] whitespace-nowrap"
        style={{ borderColor: v.warnBtn.border, background: v.warnBtn.bg, color: v.warnBtn.fg }}
      >
        <Warn size={13} />Warnings<span className="mono text-[11px]">{v.warnCount}</span>
      </button>
    </div>
  );
}

function LogRow({ r }: { r: LogRowVM }) {
  if (r.isGroup) {
    return (
      <div className="flex items-center gap-[10px] pt-[14px] px-[14px] pb-[6px] text-[12px] text-muted">
        <span className="font-medium whitespace-nowrap overflow-hidden text-ellipsis max-w-[70%]">{r.text}</span>
        <span className="flex-1 h-[1px] bg-surface-2" />
        <span className="mono text-[11px] text-muted">{r.when}</span>
      </div>
    );
  }
  return (
    <div className="rise">
      <button
        onClick={() => ui.toggleLogOpen(r.id)} aria-expanded={r.open}
        className={'lrow mono w-full min-h-[28px] py-[4px] pr-[14px] pl-[12px] border-l-2 items-baseline text-left text-[12.5px] leading-[20px] ' + COLS}
        style={{ borderLeftColor: r.edge, background: r.bg }}
      >
        <span className="text-muted whitespace-nowrap">{r.tm}<span className="text-subtle">{r.ms}</span></span>
        <span className="justify-self-start px-[5px] rounded-[4px] text-[11px] leading-[18px]" style={{ color: r.lvlColor, background: r.lvlBg }}>{r.lvl}</span>
        <span className="flex items-center gap-[6px] whitespace-nowrap" style={{ color: r.srcColor }}><span className="w-[6px] h-[6px] flex-none rounded-[2px]" style={{ background: r.srcColor }} />{r.src}</span>
        <span className="whitespace-nowrap overflow-hidden text-ellipsis" style={{ color: r.textColor }}>{r.text}</span>
      </button>
      {r.open && <LogDetails details={r.details} />}
    </div>
  );
}

function LogDetails({ details }: { details: { k: string; v: string }[] }) {
  return (
    <div className="rise mono mt-[2px] mr-[14px] mb-[10px] ml-[186px] py-[10px] px-[12px] rounded-[8px] bg-bg border border-line-soft grid grid-cols-[72px_minmax(0,1fr)] gap-x-[12px] gap-y-[5px] text-[12px] leading-[18px]">
      {details.map((dt) => (
        <Fragment key={dt.k}>
          <span className="text-muted">{dt.k}</span>
          <span className="text-text-2 [overflow-wrap:anywhere]">{dt.v}</span>
        </Fragment>
      ))}
    </div>
  );
}

export function LogsTab({ v }: { v: LogsVM }) {
  return (
    <div className="absolute inset-y-[18px] inset-x-[24px] flex flex-col border border-line rounded-[12px] bg-bg overflow-hidden">
      <Toolbar v={v} />
      <div className={'mono flex-none h-[30px] px-[14px] bg-surface border-b border-line-soft items-center text-[11px] text-muted tracking-[0.04em] uppercase ' + COLS}>
        <span>Time</span><span>Level</span><span>Source</span><span>Message</span>
      </div>
      {/* column-reverse keeps the newest in view */}
      <div className="flex-1 min-h-0 overflow-y-auto flex flex-col-reverse">
        <div className="pt-[4px] pb-[10px]">
          {v.noLogs && (
            <div className="py-[56px] px-[20px] flex flex-col items-center gap-[12px] text-muted">
              {v.emptyAll ? 'No logs yet.' : 'No lines match these filters.'}
              {!v.emptyAll && <button onClick={ui.clearLogFilters} className="h-[30px] px-[12px] rounded-[8px] border border-line bg-transparent text-[13px]">Clear filters</button>}
            </div>
          )}
          {v.logRows.map((r) => <LogRow key={r.key} r={r} />)}
        </div>
      </div>
      <div className="mono flex-none h-[34px] px-[14px] bg-surface border-t border-line-soft flex items-center gap-[14px] text-[12px] text-muted whitespace-nowrap overflow-hidden">
        <span>{v.logFoot}</span>
        <span className="ml-auto font-sans">Click a line for details</span>
        <span className="flex items-center gap-[8px] font-sans" style={{ color: v.tail.color }}>
          {v.tail.live ? <span className="pulse w-[7px] h-[7px] rounded-full bg-accent" /> : <span className="w-[7px] h-[7px] rounded-full bg-ok" />}
          {v.tail.text}
        </span>
      </div>
    </div>
  );
}
