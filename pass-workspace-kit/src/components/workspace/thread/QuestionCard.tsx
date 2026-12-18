import { engine } from '@/lib/store';
import type { AskVM } from '@/lib/view/thread';
import { ArrowRight, SoftOk } from '../icons';

export function QuestionCard({ a }: { a: AskVM }) {
  return (
    <div className="ease border rounded-[12px] bg-surface overflow-hidden" style={{ borderColor: a.askBorder, boxShadow: a.askGlow }}>
      <div className="ease pt-[14px] px-[14px] pb-[12px] flex gap-[10px]" style={{ background: a.askHead }}>
        <span className="w-[20px] h-[20px] flex-none mt-[1px] rounded-full bg-accent text-on-accent grid place-items-center text-[12px] font-semibold">?</span>
        <div className="min-w-0">
          <p className="text-[15px] leading-[22px] font-medium">{a.q}</p>
          <p className="mt-[2px] text-[13px] text-muted">{a.sub}</p>
        </div>
      </div>
      {a.pending && a.options.map((op) => (
        <button
          key={op.key} onClick={() => engine.answer(op)}
          className="row ease w-full min-h-[54px] py-[8px] px-[14px] border-t border-line-soft flex items-center gap-[12px] text-left"
          style={{ background: 'transparent' }}
        >
          <span className="mono w-[22px] h-[22px] flex-none rounded-[6px] border border-line text-muted text-[11px] grid place-items-center">{op.n}</span>
          <span className="flex-1 min-w-0">
            <span className="block text-[14px]">{op.label}</span>
            <span className="block text-[12px] leading-[17px] text-muted">{op.sub}</span>
          </span>
          <ArrowRight size={14} stroke="#6b6b6b" className="flex-none" />
        </button>
      ))}
      {a.answered && (
        <div className="rise py-[10px] px-[14px] border-t border-line-soft flex items-center gap-[10px] text-[14px]">
          <SoftOk />
          <span className="text-muted">Answer</span>
          <span className="min-w-0">{a.answer}</span>
        </div>
      )}
    </div>
  );
}
