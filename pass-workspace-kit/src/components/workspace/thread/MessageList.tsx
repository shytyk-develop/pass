import { useLayoutEffect, useRef } from 'react';
import type { WorkspaceState } from '@/lib/engine/types';
import type { MessageVM } from '@/lib/view/thread';
import { AuditBlock } from './AuditBlock';
import { Backdrop } from './Backdrop';
import { DeployRow } from './DeployRow';
import { EmptyState } from './EmptyState';
import { PassBlock } from './PassBlock';
import { PersonMessage } from './PersonMessage';

/** How far up each conversation was read, by its first message. */
const places = new Map<number, number>();
const placeOf = (first: number) => places.get(first) ?? 0;
const setPlace = (first: number, top: number) => { if (top) places.set(first, top); else places.delete(first); };

/** A new message pushes the ones above it up. They glide there instead of jumping. */
function useGlide(messages: MessageVM[]) {
  const list = useRef<HTMLDivElement>(null);
  const height = useRef(0);
  const before = useRef<number[]>([]);
  useLayoutEffect(() => {
    const node = list.current;
    if (!node) return;
    const seen = new ResizeObserver(() => { height.current = node.offsetHeight; });
    seen.observe(node);
    return () => seen.disconnect();
  }, []);
  const ids = messages.map((m) => m.id).join();
  useLayoutEffect(() => {
    const node = list.current;
    const now = ids ? ids.split(',').map(Number) : [];
    const was = before.current;
    before.current = now;
    if (!node) return;
    const view = node.parentElement as HTMLElement;
    if (was[0] !== now[0]) view.scrollTop = placeOf(now[0]);
    if (!was.length || was[0] !== now[0]) return; // another conversation
    const by = Math.max(-view.clientHeight, Math.min(view.clientHeight, node.offsetHeight - height.current));
    height.current = node.offsetHeight;
    // Somebody reading further up must not be moved.
    if (!by || view.scrollTop < -4 || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    node.animate([{ transform: `translateY(${by}px)` }, { transform: 'none' }], { duration: 520, easing: 'cubic-bezier(.32,.72,0,1)' });
  }, [ids]);
  return list;
}

/** `audit`: the last audit is told about before the messages, or in their place. */
export function MessageList({ empty, audit, load, hasSite, opening, still, messages }: { empty: boolean; audit: boolean; load: WorkspaceState['load']; hasSite: boolean; opening: boolean; still: number; messages: MessageVM[] }) {
  const list = useGlide(messages);
  const fresh = empty && !audit && hasSite && typeof load !== 'object' && !(load === 'loading' && opening);
  return (
    <div className="relative flex-1 min-h-0 flex flex-col">
      <Backdrop on={fresh} leaves={messages.length > 0 && Math.abs(messages[0].id) > still} />
      {/* column-reverse keeps the newest in view */}
      <div onScroll={(e) => { if (messages.length) setPlace(messages[0].id, e.currentTarget.scrollTop); }} className="relative flex-1 min-h-0 overflow-y-auto overflow-x-hidden flex flex-col-reverse">
        <div ref={list} className="pt-[22px] px-[20px] pb-[12px] flex flex-col gap-[22px]">
          {audit && <AuditBlock />}
          {empty && !audit && <EmptyState load={load} hasSite={hasSite} opening={opening} />}
          {messages.map((m) => (
            <div key={m.id} className={Math.abs(m.id) > still ? 'appear' : 'still'} style={{ marginTop: m.mt }}>
              {m.type === 'person' && <PersonMessage who={m.who} initials={m.initials} avatar={m.avatar} text={m.text} time={m.time} />}
              {m.type === 'pass' && <PassBlock m={m} />}
              {m.type === 'deploy' && <DeployRow status={m.status} ver={m.ver} detail={m.detail} who={m.who} time={m.time} />}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
