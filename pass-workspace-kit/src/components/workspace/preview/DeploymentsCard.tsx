import { engine } from '@/lib/store';
import { Revert } from '../icons';

type Deploy = { v: number; label: string; title: string; who: string; when: string; sep: string; current: boolean; canRollback: boolean; badgeBg: string; badgeFg: string };

export function DeploymentsCard({ deploys, host }: { deploys: Deploy[]; host: string }) {
  return (
    <div className="border border-line rounded-[12px] bg-bg overflow-hidden">
      <div className="h-[44px] px-[14px] bg-surface border-b border-line-soft flex items-center gap-[8px]">
        <span className="font-medium">Deployments</span>
        <span className="mono ml-auto text-[12px] text-muted">{host}</span>
      </div>
      {deploys.length === 0 && (
        <div className="min-h-[52px] py-[12px] px-[14px] text-[13px] text-muted">No deploys yet.</div>
      )}
      {deploys.map((dp) => (
        <div key={dp.v} className="rise min-h-[52px] py-[8px] px-[14px] flex items-center gap-[12px]" style={{ borderTop: dp.sep }}>
          <span className="mono min-w-[34px] h-[22px] px-[6px] rounded-[6px] text-[12px] grid place-items-center" style={{ background: dp.badgeBg, color: dp.badgeFg }}>{dp.label}</span>
          <span className="flex-1 min-w-0">
            <span className="block whitespace-nowrap overflow-hidden text-ellipsis">{dp.title}</span>
            <span className="block text-[12px] leading-[16px] text-muted">{dp.who} · {dp.when}</span>
          </span>
          {dp.current && (
            <span className="h-[22px] px-[8px] rounded-[999px] text-ok text-[12px] inline-flex items-center gap-[6px]" style={{ background: 'rgba(62,207,142,0.12)' }}>
              <span className="w-[6px] h-[6px] rounded-full bg-ok" />Current
            </span>
          )}
          {dp.canRollback && (
            <button onClick={() => engine.rollback(dp.v)} className="h-[28px] px-[10px] rounded-[7px] border border-line bg-transparent text-[12px] text-muted flex items-center gap-[6px]">
              <Revert size={12} />Roll back
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
