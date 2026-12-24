import type { ApiAgent } from '@/lib/engine/client';
import { ui, useWorkspace } from '@/lib/store';

const OFFER: Record<Exclude<ApiAgent['state'], 'ready'>, [text: string, button: string]> = {
  not_connected: ['Claude isn’t enabled for this site yet, so nothing was sent.', 'Enable Claude'],
  changed: ['Claude’s file in the repository was changed, so nothing was sent.', 'See what to do'],
  blocked: ['GitHub is holding back Pass’s file, so nothing was sent.', 'See what to do'],
  needs_token: ['Claude needs its token in the repository’s secrets before it can work here.', 'Add your token'],
};

/** Shown above the message field instead of sending a request that nobody would work on. */
export function AgentOffer() {
  const agent = useWorkspace((s) => s.agent);
  const offered = useWorkspace((s) => s.offerAgent);
  const typed = useWorkspace((s) => !!s.draft.trim());
  if (!offered || !agent || agent.state === 'ready') return null;
  const [text, button] = OFFER[agent.state];
  return (
    <div role="status" className="rise flex-none mx-[16px] mt-[12px] py-[12px] px-[14px] border border-accent-line rounded-[12px] bg-accent-soft flex items-center gap-[12px]">
      <p className="flex-1 min-w-0 text-[13px] leading-[19px]">{text}{typed && ' Your text stays below.'}</p>
      <button onClick={() => ui.openPanel('claude')} className="flex-none h-[32px] px-[12px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold">{button}</button>
    </div>
  );
}
