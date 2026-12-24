'use client';
import { useView } from '@/lib/view';
import { composerView } from '@/lib/view/composer';
import { threadView } from '@/lib/view/thread';
import { AgentOffer } from './AgentOffer';
import { Composer } from './Composer';
import { MessageList } from './MessageList';
import { ThreadHeader } from './ThreadHeader';

export function ThreadPanel() {
  const t = useView(threadView);
  const c = useView(composerView);
  return (
    <section className="flex-[0_1_460px] min-w-[380px] border-r border-line-soft flex flex-col min-h-0">
      <ThreadHeader title={t.threadTitle} chip={t.chip} host={t.siteHost} />
      <MessageList empty={t.empty} load={t.load} hasSite={t.hasSite} messages={t.messages} />
      <AgentOffer />
      <Composer c={c} />
    </section>
  );
}
