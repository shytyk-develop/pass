import { engine, ui } from '@/lib/store';
import type { ChipsVM } from '@/lib/view/thread';

export function ChipRow({ c }: { c: ChipsVM }) {
  return (
    <div className="rise flex items-center gap-[8px] flex-wrap">
      {c.label && <span className="text-[12px] text-muted">{c.label}</span>}
      {c.items.map((cp) => (
        <button
          key={cp.text} onClick={() => { if (cp.act) ui.act(cp.act); else if (cp.send) engine.submit(cp.send); }}
          className="ease h-[32px] px-[12px] rounded-[999px] border border-accent-line bg-accent-soft text-[13px] text-accent-text"
        >
          {cp.text}
        </button>
      ))}
    </div>
  );
}
