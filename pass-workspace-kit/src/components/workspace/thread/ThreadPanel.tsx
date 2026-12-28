'use client';
import { useView } from '@/lib/view';
import { composerView } from '@/lib/view/composer';
import { threadView } from '@/lib/view/thread';
import { useWorkspace } from '@/lib/store';
import { Bone, ChatBones, Veil } from '../Veil';
import { AgentOffer } from './AgentOffer';
import { Composer } from './Composer';
import { MessageList } from './MessageList';
import { ThreadHeader } from './ThreadHeader';

export function ThreadPanel() {
  const t = useView(threadView);
  const c = useView(composerView);
  const turning = useWorkspace((s) => s.turning);
  return (
    <section className="flex-[0_1_460px] max-[1199.98px]:basis-[380px] min-w-[380px] border-r border-line-soft flex flex-col min-h-0">
      <div className="relative flex-none">
        <ThreadHeader key={t.siteId} title={t.threadTitle} chip={t.chip} host={t.siteHost} />
        <Veil on={turning} className="inset-x-0 top-0 bottom-px"><div className="h-full px-[18px] flex items-center gap-[12px]"><Bone w={112} h={12} /><Bone w={72} /></div></Veil>
      </div>
      <div className="relative flex-1 min-h-0 flex flex-col">
        <MessageList empty={t.empty} audit={t.audit} load={t.load} opening={t.opening} still={t.still} hasSite={t.hasSite} messages={t.messages} />
        <Veil on={turning}><ChatBones /></Veil>
      </div>
      <AgentOffer />
      <Composer c={c} />
    </section>
  );
}
