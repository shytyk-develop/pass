import { SITE } from '@/lib/config';
import { Check, Spinner } from '../icons';

type Row = { key: string; title: string; meta: string; isWorking: boolean; isBlue: boolean; isLive: boolean; isGrey: boolean; checkColor: string; bg: string; fg: string; metaColor: string };

export function RequestHistory({ history, empty, navQ }: { history: Row[]; empty: boolean; navQ: string }) {
  return (
    <>
      <p className="mt-[14px] h-[28px] px-[8px] flex items-center text-[12px] text-subtle">Requests<span className="ml-[6px] text-subtle">· {SITE.name}</span></p>
      {history.map((h) => (
        <div key={h.key} className="ease h-[34px] px-[8px] rounded-[7px] flex items-center gap-[10px] text-[13px]" style={{ background: h.bg }}>
          <span className="w-[14px] h-[14px] flex-none grid place-items-center">
            {h.isWorking && <Spinner size={13} />}
            {h.isBlue && <span className="w-[7px] h-[7px] rounded-full bg-accent-text" />}
            {h.isLive && <Check size={13} sw={2.6} stroke="none" style={{ stroke: h.checkColor }} />}
            {h.isGrey && <span className="w-[7px] h-[7px] rounded-[2px] bg-subtle" />}
          </span>
          <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis" style={{ color: h.fg }}>{h.title}</span>
          <span className="mono text-[11px] whitespace-nowrap" style={{ color: h.metaColor }}>{h.meta}</span>
        </div>
      ))}
      {empty && navQ && <p className="py-[6px] px-[8px] text-[13px] text-muted">Nothing matches “{navQ}”.</p>}
      {empty && !navQ && <p className="py-[6px] px-[8px] text-[13px] text-muted">No requests yet.</p>}
    </>
  );
}
