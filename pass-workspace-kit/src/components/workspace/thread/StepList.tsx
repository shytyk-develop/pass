import { ui } from '@/lib/store';
import type { StepVM } from '@/lib/view/thread';
import { Check, FileIcon, Lines, Pencil, SearchStep, Spinner, Terminal, Warn } from '../icons';

function StepIcon({ sp }: { sp: StepVM }) {
  if (sp.running) return <Spinner size={12} />;
  switch (sp.type) {
    case 'read': return <FileIcon size={12} />;
    case 'search': return <SearchStep size={12} />;
    case 'edit': return <Pencil size={12} />;
    case 'check': return <Check size={12} />;
    case 'warn': return <Warn size={12} />;
    default: return <Terminal size={12} />;
  }
}

export function StepList({ steps, hasLog, logLabel, agent }: { steps: StepVM[]; hasLog: boolean; logLabel: string; agent: string }) {
  return (
    <div className="pt-[2px] pr-[12px] pb-[12px] pl-[40px] flex flex-col gap-[6px]">
      {steps.map((sp, i) => (
        <div key={i} className="rise flex items-center gap-[10px] text-[13px]" style={{ color: sp.color }}>
          <span className="w-[22px] h-[22px] flex-none rounded-[6px] bg-surface-2 border border-line-soft grid place-items-center"><StepIcon sp={sp} /></span>
          <span className={(sp.running ? 'shimmer ' : '') + 'mono text-[12px]'}>{sp.text}</span>
        </div>
      ))}
      {hasLog && (
        <button
          onClick={() => ui.openLogs(agent as `agent-${number}`)}
          className="ease self-start mt-[2px] ml-[32px] h-[26px] px-[8px] rounded-[6px] border border-line bg-transparent text-muted text-[12px] flex items-center gap-[6px]"
        >
          <Lines size={12} />{logLabel}
        </button>
      )}
    </div>
  );
}
