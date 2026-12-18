import type { diffsView } from '@/lib/view/preview';

export function ChangesTab({ diffs }: { diffs: ReturnType<typeof diffsView> }) {
  return (
    <div className="max-w-[860px] mx-auto flex flex-col gap-[14px]">
      {diffs.length === 0 && (
        <div className="h-[200px] rounded-[12px] border border-dashed border-line grid place-items-center text-muted">No changes yet. Send a request to see the code the agents write.</div>
      )}
      {diffs.map((d) => (
        <div key={d.key} className="rise border border-line rounded-[12px] overflow-hidden bg-surface">
          <div className="h-[42px] px-[14px] border-b border-line-soft flex items-center gap-[10px]">
            <span className="mono text-[13px]">{d.file}</span>
            <span className="mono text-[12px] text-ok">{d.stats}</span>
            <span className="ml-auto text-[12px] text-muted">{d.title}</span>
          </div>
          <div className="mono py-[8px] text-[12.5px] leading-[22px]">
            {d.lines.map((ln, i) => (
              <div key={i} className="flex px-[14px] whitespace-pre" style={{ background: ln.bg, color: ln.color }}>
                <span className="w-[18px] flex-none" style={{ color: ln.signColor }}>{ln.sign}</span>{ln.text}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
