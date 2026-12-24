import type { MessageVM } from '@/lib/view/thread';
import { Logo } from '../icons';
import { ChipRow } from './ChipRow';
import { PlanCard } from './PlanCard';
import { QuestionCard } from './QuestionCard';
import { ResultCard } from './ResultCard';
import { RunLink } from './RunLink';
import { ThinkBlock } from './ThinkBlock';

export function PassBlock({ m }: { m: Extract<MessageVM, { type: 'pass' }> }) {
  return (
    <div className="flex gap-[12px]">
      <span className="w-[28px] flex-none">
        {m.showHead && <span className="w-[28px] h-[28px] grid place-items-center"><Logo size={26} /></span>}
      </span>
      <div className="flex-1 min-w-0 flex flex-col gap-[10px]">
        {m.showHead && <p className="text-[12px] text-muted">Pass<span className="mono ml-[8px] text-[11px] text-subtle">{m.time}</span></p>}
        {m.think && <ThinkBlock t={m.think} />}
        {m.ask && <QuestionCard a={m.ask} />}
        {m.text !== undefined && <p className="text-[15px] leading-[23px] text-text-2">{m.text}</p>}
        {m.href && <RunLink href={m.href} />}
        {m.plan && <PlanCard p={m.plan} />}
        {m.result && <ResultCard r={m.result} />}
        {m.chips && <ChipRow c={m.chips} />}
      </div>
    </div>
  );
}
