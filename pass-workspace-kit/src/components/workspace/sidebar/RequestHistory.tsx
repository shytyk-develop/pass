import type { ReactNode } from 'react';
import { api } from '@/lib/store';
import { Check, Spinner } from '../icons';

type Row = { id: string | null; key: string; title: string; meta: string; isWorking: boolean; isBlue: boolean; isLive: boolean; isGrey: boolean; checkColor: string; bg: string; fg: string; metaColor: string };

export function RequestHistory({ history, empty, loading, siteName, navQ }: { history: Row[]; empty: boolean; loading: boolean; siteName: string; navQ: string }) {
  return (
    <>
      <p className="mt-[14px] h-[28px] px-[8px] flex items-center text-[12px] text-subtle">Requests{siteName && <span className="ml-[6px] min-w-0 whitespace-nowrap overflow-hidden text-ellipsis">· {siteName}</span>}</p>
      {history.map((h) => (
        <Line key={h.key} id={h.id} title={h.title} bg={h.bg}>
          <span className="w-[14px] h-[14px] flex-none grid place-items-center">
            {h.isWorking && <Spinner size={13} />}
            {h.isBlue && <span className="w-[7px] h-[7px] rounded-full bg-accent-text" />}
            {h.isLive && <Check size={13} sw={2.6} stroke="none" style={{ stroke: h.checkColor }} />}
            {h.isGrey && <span className="w-[7px] h-[7px] rounded-[2px] bg-subtle" />}
          </span>
          <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis" style={{ color: h.fg }}>{h.title}</span>
          <span className="mono text-[11px] whitespace-nowrap" style={{ color: h.metaColor }}>{h.meta}</span>
        </Line>
      ))}
      {empty && navQ && <p className="py-[6px] px-[8px] text-[13px] text-muted">Nothing matches “{navQ}”.</p>}
      {empty && !navQ && !loading && <p className="py-[6px] px-[8px] text-[13px] text-muted">No requests yet.</p>}
    </>
  );
}

/** A request of a connected site opens on click; the demo's history is only a list. */
function Line({ id, title, bg, children }: { id: string | null; title: string; bg: string; children: ReactNode }) {
  const look = 'ease h-[34px] px-[8px] rounded-[7px] flex items-center gap-[10px] text-[13px]';
  if (!id) return <div className={look} style={{ background: bg }}>{children}</div>;
  return (
    <button title={title} onClick={() => void api?.openRequest(id)} className={look + ' row w-full border-0 text-left'} style={{ background: bg }}>
      {children}
    </button>
  );
}
