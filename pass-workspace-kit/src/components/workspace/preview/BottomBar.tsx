import { ENGINE } from '@/lib/config';
import { engine, ui } from '@/lib/store';
import type { BarVM } from '@/lib/view/bar';
import { ArrowUpRight, Check, Lines, Revert, Spinner } from '../icons';

const OPEN_SITE = 'h-[40px] px-[16px] rounded-[9px] bg-accent text-on-accent flex items-center gap-[8px] font-semibold';

const Dot = () => <span className="w-[10px] h-[10px] rounded-full bg-accent" style={{ boxShadow: '0 0 0 4px rgba(255,255,255,0.07)' }} />;

function Text({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="flex-1 min-w-0">
      <p className="text-[14px]">{title}</p>
      <p className="text-[12px] text-muted">{sub}</p>
    </div>
  );
}

export function BottomBar({ bar }: { bar: BarVM }) {
  return (
    <div className="ease flex-none min-h-[68px] py-[12px] px-[18px] border-t flex items-center gap-[12px]" style={{ background: bar.bg, borderTopColor: bar.line }}>
      {bar.review && (
        <>
          <Dot />
          <Text title={bar.title} sub="Nothing is live yet. Ask for changes in the chat, or approve." />
          <button onClick={ui.askChanges} className="h-[40px] px-[16px] rounded-[9px] border border-line bg-transparent font-medium">Request changes</button>
          <button onClick={() => engine.approve()} className="h-[40px] px-[18px] rounded-[9px] border-0 bg-accent text-on-accent font-semibold flex items-center gap-[8px]">
            <Check size={14} sw={2.6} />Approve and ship
          </button>
        </>
      )}
      {bar.question && (
        <>
          <Dot />
          <Text title={bar.title} sub={bar.sub} />
        </>
      )}
      {bar.working && (
        <>
          <Spinner size={16} />
          <Text title={bar.title} sub="Every step shows up in Logs." />
          <button onClick={ui.toggleLogs} className="h-[32px] px-[12px] rounded-[8px] border border-line bg-transparent text-[13px] flex items-center gap-[6px] whitespace-nowrap">
            <Lines size={13} />{bar.logsBtn}
          </button>
          <span className="mono text-[12px] text-muted">{bar.count}</span>
          <span className="w-[140px] h-[4px] rounded-[2px] bg-surface-2 overflow-hidden">
            <span className="block h-full bg-accent rounded-[2px]" style={{ width: bar.pct, transition: 'width .6s cubic-bezier(.22,1,.36,1)' }} />
          </span>
        </>
      )}
      {bar.live && (
        <>
          <span className="w-[10px] h-[10px] rounded-full bg-ok" style={{ boxShadow: '0 0 0 4px rgba(62,207,142,0.15)' }} />
          <Text title={bar.title} sub={bar.sub} />
          {bar.canRollback && (
            <button onClick={ui.rollbackPrev} className="h-[40px] px-[14px] rounded-[9px] border border-line bg-transparent font-medium flex items-center gap-[8px]">
              <Revert size={14} />{bar.rbLabel}
            </button>
          )}
          {bar.openHref ? (
            <a href={bar.openHref} target="_blank" rel="noopener noreferrer" className={OPEN_SITE}>Open site<ArrowUpRight size={13} /></a>
          ) : ENGINE === 'mock' && (
            <button onClick={ui.showLiveSite} className={OPEN_SITE + ' border-0'}>Open site<ArrowUpRight size={13} /></button>
          )}
        </>
      )}
    </div>
  );
}
