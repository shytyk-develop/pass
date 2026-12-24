import { bindResult } from '@/lib/focus';
import { engine, ui } from '@/lib/store';
import type { ResultVM } from '@/lib/view/thread';
import { ActionButton } from '../ActionButton';
import { ArrowRight, Check, OkBadge, SoftOk, Warn } from '../icons';

export function ResultCard({ r }: { r: ResultVM }) {
  return (
    <div ref={r.isActive ? bindResult : undefined} tabIndex={-1} className="ease border rounded-[12px] bg-surface overflow-hidden outline-none" style={{ borderColor: r.resBorder }}>
      <div className="ease h-[44px] px-[14px] border-b border-line-soft flex items-center gap-[10px]" style={{ background: r.resHead }}>
        {r.isActive && <span className="w-[8px] h-[8px] flex-none rounded-full bg-accent" style={{ boxShadow: '0 0 0 4px rgba(255,255,255,0.07)' }} />}
        {r.isIdle && <span className="w-[8px] h-[8px] flex-none rounded-full bg-accent" />}
        {r.isShipped && <OkBadge />}
        {r.isSuperseded && <span className="w-[8px] h-[8px] flex-none rounded-full bg-line" />}
        <span className="text-[14px] font-medium whitespace-nowrap">{r.resTitle}</span>
        <span className="mono ml-auto text-[12px] text-muted whitespace-nowrap">{r.resDur}</span>
      </div>
      {r.changes.map((ch) => (
        <button
          key={ch.key} onClick={() => ui.openPanel('changes')}
          className="row ease w-full min-h-[44px] py-[8px] px-[14px] flex items-center gap-[10px] text-left"
          style={{ borderTop: ch.sep, background: 'transparent' }}
        >
          <span className="mono h-[22px] px-[7px] rounded-[6px] bg-surface-2 border border-line text-[11px] text-muted inline-flex items-center gap-[6px] whitespace-nowrap">{ch.file}<span className="text-ok">{ch.stats}</span></span>
          <span className="flex-1 min-w-0 text-[14px] whitespace-nowrap overflow-hidden text-ellipsis">{ch.title}</span>
          <ArrowRight size={14} stroke="#6b6b6b" className="flex-none" />
        </button>
      ))}
      {r.model && (
        <div className="min-h-[40px] py-[8px] px-[14px] border-t border-line-soft flex items-center gap-[10px] text-[13px]">
          <span className="text-muted">Made by</span><span className="mono ml-auto text-[11px] whitespace-nowrap">Claude {r.model}</span>
        </div>
      )}
      {r.showChecks && (
        <div className="min-h-[40px] py-[8px] px-[14px] border-t border-line-soft flex items-center gap-[10px] text-[13px]">
          <SoftOk /><span>{r.checkLabel}</span>
          {r.checkDetail && <span className="mono ml-auto text-[11px] text-muted whitespace-nowrap">{r.checkDetail}</span>}
        </div>
      )}
      {r.warns.map((w, i) => (
        <div key={i} className="min-h-[40px] py-[8px] px-[14px] border-t border-line-soft flex items-center gap-[10px] text-[13px]" style={{ background: 'rgba(245,166,35,0.05)', color: '#f5c46b' }}>
          <Warn size={13} className="flex-none" /><span className="min-w-0">{w}</span>
        </div>
      ))}
      {(r.isActive || r.ship !== 'idle') && (
        <div className={'py-[12px] px-[14px] border-t border-line-soft flex items-center gap-[8px] flex-wrap' + (r.ship === 'done' ? ' leaves' : '')}>
          <ActionButton status={r.ship} onClick={() => engine.approve()} busy="Shipping…" done={r.shipped} failed="Didn’t ship">
            <Check size={13} sw={2.6} />Approve and ship
          </ActionButton>
          <button onClick={() => ui.openPanel('changes')} className="h-[36px] px-[12px] rounded-[8px] border border-line bg-transparent text-[13px]">View changes</button>
        </div>
      )}
      {r.isShipped && r.ship === 'idle' && (
        <div className="rise py-[11px] px-[14px] border-t border-line-soft flex items-center gap-[8px] text-[13px] text-muted">
          <Check size={13} sw={2.6} stroke="none" className="flex-none" style={{ stroke: 'var(--ok)' }} />{r.shippedText}
        </div>
      )}
      {r.isSuperseded && <div className="py-[11px] px-[14px] border-t border-line-soft text-[13px] text-muted">{r.supersededText}</div>}
    </div>
  );
}
