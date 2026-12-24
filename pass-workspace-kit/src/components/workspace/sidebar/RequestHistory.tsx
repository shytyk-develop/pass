import type { ReactNode } from 'react';
import { onRest } from '@/lib/hover';
import { api } from '@/lib/store';
import { Spinner } from '../icons';
import { HistoryBones } from '../Veil';

type Row = { id: string | null; key: string; title: string; meta: string; by: string; open: boolean; isWorking: boolean; isWaiting: boolean; isNow: boolean };

export function RequestHistory({ history, loading, navQ }: { history: Row[]; loading: boolean; navQ: string }) {
  if (!history.length && loading) return <div role="status" aria-label="Loading the requests" className="late"><div className="bones"><HistoryBones /></div></div>;
  if (!history.length) {
    const words = navQ ? `Nothing matches “${navQ}”.` : 'No requests yet.';
    return <p className="py-[6px] px-[8px] text-[13px] text-subtle break-words">{words}</p>;
  }
  return (
    <div className="flex flex-col gap-[2px]">
      {history.map((h) => (
        <Line key={h.key} id={h.id} title={h.title} open={h.open}>
          <span className="flex-1 min-w-0">
            <span className="block truncate">{h.title}</span>
            {h.by && <span className="block truncate text-[11px] leading-[15px] text-subtle">{h.by}</span>}
          </span>
          {h.isWorking
            ? <span title={h.meta} className="flex-none grid place-items-center"><Spinner size={13} /><span className="sr-only">{h.meta}</span></span>
            : (
              <span className={`flex-none flex items-center gap-[6px] mono text-[11px] whitespace-nowrap ${h.isNow ? 'text-ok' : h.isWaiting ? 'text-text' : 'text-subtle'}`}>
                {h.isWaiting && <span className="w-[6px] h-[6px] rounded-full bg-current" />}{h.meta}
              </span>
            )}
        </Line>
      ))}
    </div>
  );
}

/** A request of a connected site opens on click; the demo's history is only a list. */
function Line({ id, title, open, children }: { id: string | null; title: string; open: boolean; children: ReactNode }) {
  const look = `relative w-full min-h-[32px] py-[5px] px-[8px] rounded-[8px] flex items-center gap-[10px] text-[13px] ${open ? 'bg-surface-2 text-text' : 'bg-transparent text-muted'}`;
  if (!id) return <div className={look}>{children}</div>;
  return (
    <button title={title} aria-current={open} onClick={() => void api?.openRequest(id)} {...onRest(() => api?.expectRequest(id))} className={look + ' nav-row border-0 text-left'}>
      {children}
    </button>
  );
}
