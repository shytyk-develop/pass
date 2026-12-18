import { ui } from '@/lib/store';
import type { ThinkVM } from '@/lib/view/thread';
import { Chevron } from '../icons';

export function ThinkBlock({ t }: { t: ThinkVM }) {
  return (
    <div className="flex flex-col gap-[8px]">
      {t.thinking && <span className="shimmer self-start text-[14px]">Reading the request…</span>}
      {t.thought && (
        <button
          onClick={() => ui.setOpen(t.key, !t.openRaw)}
          className="ease self-start h-[24px] p-0 border-0 bg-transparent text-muted text-[14px] flex items-center gap-[4px]"
        >
          {t.dur}
          <Chevron size={14} style={{ transform: `rotate(${t.chev})`, transition: 'transform .2s ease' }} />
        </button>
      )}
      {t.open && (
        <div className="border-l-2 border-line py-[2px] pl-[14px] flex flex-col gap-[6px] text-[14px] leading-[21px] text-muted">
          {t.lines.map((text, i) => <p key={i} className="rise">{text}</p>)}
        </div>
      )}
    </div>
  );
}
