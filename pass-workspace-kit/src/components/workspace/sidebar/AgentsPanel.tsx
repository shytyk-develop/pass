type Agent = { name: string; color: string; busy: boolean; state: string; stateColor: string };

export function AgentsPanel({ agents, free, freeColor }: { agents: Agent[]; free: string; freeColor: string }) {
  return (
    <div className="flex-none pt-[8px] px-[12px] pb-[10px] border-t border-line-soft">
      <p className="h-[28px] px-[8px] flex items-center text-[12px] text-subtle">Agents<span className="mono ease ml-auto text-[11px]" style={{ color: freeColor }}>{free}</span></p>
      {agents.map((ag) => (
        <div key={ag.name} className="h-[30px] px-[8px] flex items-center gap-[10px]">
          <span className={(ag.busy ? 'pulse ' : '') + 'w-[8px] h-[8px] flex-none rounded-[2px]'} style={{ background: ag.color }} />
          <span className="mono text-[12px] text-text-2">{ag.name}</span>
          <span className="ease ml-auto min-w-0 text-[12px] whitespace-nowrap overflow-hidden text-ellipsis" style={{ color: ag.stateColor }}>{ag.state}</span>
        </div>
      ))}
    </div>
  );
}
