import type { WorkspaceState } from '@/lib/engine/types';
import type { MessageVM } from '@/lib/view/thread';
import { DeployRow } from './DeployRow';
import { EmptyState } from './EmptyState';
import { PassBlock } from './PassBlock';
import { PersonMessage } from './PersonMessage';

export function MessageList({ empty, load, hasSite, messages }: { empty: boolean; load: WorkspaceState['load']; hasSite: boolean; messages: MessageVM[] }) {
  return (
    // column-reverse keeps the newest in view
    <div className="flex-1 min-h-0 overflow-y-auto flex flex-col-reverse">
      <div className="pt-[22px] px-[20px] pb-[12px] flex flex-col gap-[22px]">
        {empty && <EmptyState load={load} hasSite={hasSite} />}
        {messages.map((m) => (
          <div key={m.id} className="rise" style={{ marginTop: m.mt }}>
            {m.type === 'person' && <PersonMessage who={m.who} initials={m.initials} avatar={m.avatar} text={m.text} time={m.time} />}
            {m.type === 'pass' && <PassBlock m={m} />}
            {m.type === 'deploy' && <DeployRow status={m.status} ver={m.ver} detail={m.detail} who={m.who} time={m.time} />}
          </div>
        ))}
      </div>
    </div>
  );
}
