import { useState } from 'react';
import { ui } from '@/lib/store';
import { rowsAt, type Row, type Track } from '@/lib/view/activity';
import type { StepVM } from '@/lib/view/thread';
import { Glow } from '../Glow';
import { Grow, useAdded } from '../Grow';
import { FileIcon, Lines, Pencil, SearchStep, Spinner, Terminal, Warn } from '../icons';

function StepIcon({ type }: { type: StepVM['type'] }) {
  switch (type) {
    case 'read': return <FileIcon size={12} />;
    case 'search': return <SearchStep size={12} />;
    case 'edit': return <Pencil size={12} />;
    case 'check': return (
      <svg width={12} height={12} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path className="step-tick" d="m4 12 5 5L20 6" pathLength={1} />
      </svg>
    );
    case 'warn': return <Warn size={12} />;
    default: return <Terminal size={12} />;
  }
}

/** One step. When it is done, the spinner turns into its icon and the light on the text goes out. */
function Step({ sp }: { sp: Row }) {
  const { running } = sp;
  const [ran] = useState(running); // a step that was never seen running needs no spinner to fade out
  const text = sp.text.replace(/…$/, '');
  return (
    <div className="pb-[6px] flex items-center gap-[10px] text-[13px]">
      <span className="w-[22px] h-[22px] flex-none rounded-[6px] bg-surface-2 border border-line-soft grid place-items-center">
        {ran && <span className="step-spin col-start-1 row-start-1" data-on={running}><Spinner size={12} /></span>}
        <span className="step-icon col-start-1 row-start-1" data-on={!running}><StepIcon type={sp.type} /></span>
      </span>
      <span className="step-text mono text-[12px]" style={{ color: running ? 'var(--subtle)' : sp.color }}>
        {ran ? <Glow on={running}>{text}</Glow> : text}
        {ran && <span className="step-dots" data-on={running}>…</span>}
      </span>
    </div>
  );
}

export function StepList({ steps, track, now, hasLog, logLabel, agent }: { steps: StepVM[]; track?: Track; now: number; hasLog: boolean; logLabel: string; agent: string }) {
  const rows = rowsAt(steps, track, now);
  const added = useAdded(rows.map((r) => r.key));
  const logAdded = useAdded(hasLog ? ['log'] : []);
  return (
    <div className="pt-[2px] pr-[12px] pb-[12px] pl-[40px] flex flex-col">
      {rows.map((sp) => <Grow key={sp.key} added={added(sp.key)} gone={sp.gone}><Step sp={sp} /></Grow>)}
      {hasLog && (
        <Grow added={logAdded('log')}>
          <button
            onClick={() => ui.openLogs(agent as `agent-${number}`)}
            className="ease mt-[2px] ml-[32px] h-[26px] px-[8px] rounded-[6px] border border-line bg-transparent text-muted text-[12px] flex items-center gap-[6px]"
          >
            <Lines size={12} />{logLabel}
          </button>
        </Grow>
      )}
    </div>
  );
}
