import { ui } from '@/lib/store';
import type { PlanVM } from '@/lib/view/thread';
import { Chevron } from '../icons';
import { RunLink } from './RunLink';
import { TaskRow } from './TaskRow';

export function PlanCard({ p }: { p: PlanVM }) {
  return (
    <div className="border border-line rounded-[12px] overflow-hidden bg-surface">
      <button
        onClick={() => ui.setOpen(p.key, !p.planOpen)} aria-expanded={p.planOpen}
        className="row ease relative w-full h-[40px] px-[12px] flex items-center gap-[8px] text-[13px] text-left"
        style={{ borderBottom: p.planHeadLine, background: 'transparent' }}
      >
        <span className="font-medium">{p.planTitle}</span><span className="text-muted">{p.planSub}</span>
        <span className="mono ease ml-auto text-[12px]" style={{ color: p.planDoneColor }}>{p.planDone}</span>
        <Chevron size={14} stroke="#858585" className="flex-none" style={{ transform: `rotate(${p.planChev})`, transition: 'transform .2s ease' }} />
        <span
          className="absolute left-0 bottom-[-1px] h-[2px]"
          style={{ width: p.planPct, background: p.planBar, transition: 'width .6s cubic-bezier(.22,1,.36,1), background-color .3s ease' }}
        />
      </button>
      {p.planOpen && p.tasks.map((tk) => <TaskRow key={tk.key} tk={tk} />)}
      {p.planOpen && p.href && <div className="py-[9px] px-[12px] border-t border-line-soft flex"><RunLink href={p.href} /></div>}
    </div>
  );
}
