import { useNow } from '@/lib/now';
import { ui } from '@/lib/store';
import { before, beforeRun } from '@/lib/view/activity';
import type { ThinkVM } from '@/lib/view/thread';
import { Fold } from '../Fold';
import { Glow } from '../Glow';
import { Grow, useAdded } from '../Grow';
import { Chevron } from '../icons';

export function ThinkBlock({ t }: { t: ThinkVM }) {
  const now = useNow(t.thinking);
  const doing = t.since == null ? 0 : beforeRun(t.since, now);
  const added = useAdded(t.lines.map((_, i) => String(i)));
  return (
    <div className="flex flex-col gap-[8px]">
      {t.thinking && (
        <span className="self-start h-[24px] grid items-center text-[14px] text-subtle whitespace-nowrap">
          {/* The line before leaves while the new one comes in at the same place. */}
          {before(t.who).map((text, i) => (i === doing || i === doing - 1) && (
            <span key={i} className="line col-start-1 row-start-1" data-added={i > 0} data-gone={i !== doing} aria-hidden={i !== doing} style={{ opacity: i === doing ? 1 : 0 }}>
              <Glow on={i === doing}>{text}</Glow>
            </span>
          ))}
        </span>
      )}
      {t.thought && (
        <button
          onClick={() => ui.setOpen(t.key, !t.openRaw)}
          className="ease appear self-start h-[24px] p-0 border-0 bg-transparent text-muted text-[14px] flex items-center gap-[4px]"
        >
          {t.dur}
          <Chevron size={14} style={{ transform: `rotate(${t.chev})`, transition: 'transform .3s cubic-bezier(.32,.72,0,1)' }} />
        </button>
      )}
      {t.lines.length > 0 && (
        <Fold open={t.open}>
          <div className="border-l-2 border-line pt-[2px] pl-[14px] text-[14px] leading-[21px] text-muted">
            {t.lines.map((text, i) => <Grow key={i} added={added(String(i))}><p className="pb-[4px]">{text}</p></Grow>)}
          </div>
        </Fold>
      )}
    </div>
  );
}
