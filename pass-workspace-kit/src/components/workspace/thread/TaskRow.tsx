import { ui } from '@/lib/store';
import type { TaskVM } from '@/lib/view/thread';
import { Chevron, OkBadge, Revert, Spinner } from '../icons';
import { StepList } from './StepList';

function TaskIcon({ status }: { status: TaskVM['status'] }) {
  switch (status) {
    case 'working': return <Spinner size={16} />;
    case 'todo': return <span className="w-[14px] h-[14px] rounded-full border-[1.5px] border-dashed border-subtle" />;
    case 'review': return <span className="w-[16px] h-[16px] rounded-full grid place-items-center" style={{ background: 'rgba(255,255,255,0.08)' }}><span className="w-[6px] h-[6px] rounded-full bg-accent" /></span>;
    case 'reverted': return <span className="w-[16px] h-[16px] rounded-full bg-surface-2 grid place-items-center"><Revert size={9} stroke="#8f8f8f" sw={3} /></span>;
    case 'stopped': return <span className="w-[16px] h-[16px] rounded-full bg-surface-2 grid place-items-center"><span className="w-[6px] h-[6px] rounded-[1px]" style={{ background: '#8f8f8f' }} /></span>;
    case 'live': return <OkBadge />;
    default: return null;
  }
}

export function TaskRow({ tk }: { tk: TaskVM }) {
  return (
    <div style={{ borderTop: tk.sep }}>
      <button
        onClick={() => ui.setOpen(tk.key, !tk.openRaw)}
        className="row ease w-full min-h-[54px] py-[10px] px-[12px] flex items-center gap-[10px] text-left"
        style={{ background: tk.bg }}
      >
        <span className="w-[18px] h-[18px] flex-none grid place-items-center"><TaskIcon status={tk.status} /></span>
        <span className="flex-1 min-w-0">
          <span className="block text-[14px]" style={{ color: tk.titleColor }}>{tk.title}</span>
          <span className="mono flex items-center gap-[6px] text-[11px] leading-[16px] text-muted whitespace-nowrap overflow-hidden">
            <span className="w-[6px] h-[6px] flex-none rounded-[2px]" style={{ background: tk.agentColor }} />{tk.agent} · {tk.meta}
          </span>
        </span>
        {tk.hasStats && <span className="mono text-[12px] text-ok whitespace-nowrap">{tk.stats}</span>}
        <span className="ease text-[12px] whitespace-nowrap" style={{ color: tk.stateColor }}>{tk.state}</span>
        <Chevron size={14} stroke="#6b6b6b" className="flex-none" style={{ transform: `rotate(${tk.chev})`, transition: 'transform .2s ease' }} />
      </button>
      {tk.open && <StepList steps={tk.steps} hasLog={tk.hasLog} logLabel={tk.logLabel} agent={tk.agent} />}
    </div>
  );
}
