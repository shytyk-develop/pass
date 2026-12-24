import { useState } from 'react';
import { useAction } from '@/lib/action';
import type { WorkspaceState } from '@/lib/engine/types';
import { onRest } from '@/lib/hover';
import { expectRepos } from '@/lib/repos';
import { api, ui, useWorkspace } from '@/lib/store';
import { ActionButton } from '../ActionButton';
import { Logo, Plus } from '../icons';
import { ChatBones } from '../Veil';

const CARD = 'p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]';
const PRIMARY = 'self-start h-[40px] px-[16px] rounded-[8px] border-0 bg-accent text-on-accent font-semibold flex items-center gap-[8px]';

/** What the conversation shows before the first message. */
export function EmptyState({ load, hasSite, opening }: { load: WorkspaceState['load']; hasSite: boolean; opening: boolean }) {
  const host = useWorkspace((s) => s.siteHost);
  const { status, start } = useAction();
  const [why, setWhy] = useState(''); // stays on screen while it is tried again
  const failed = typeof load === 'object' ? load.error : status === 'busy' ? why : '';
  if (failed) {
    const again = async () => {
      await api?.loadAgain();
      const now = useWorkspace.getState().load;
      if (typeof now === 'object') throw new Error(now.error);
    };
    return (
      <div className={CARD}>
        <p role="alert" className="text-danger">{failed}</p>
        <ActionButton size="l" className="self-start" status={status} onClick={() => { setWhy(failed); void start(again); }} busy="Loading…" done="Loaded" failed="No answer">Try again</ActionButton>
      </div>
    );
  }
  // A new request needs nothing from the backend to be on screen. A quick answer shows nothing in between.
  if (load === 'loading' && (opening || !hasSite)) {
    return <div role="status" aria-label="Loading" className="late -mx-[20px]"><div className="bones"><ChatBones /></div></div>;
  }
  // The logo behind the chat says the rest, see Backdrop.
  return hasSite ? <h1 className="sr-only">What should change on {host}?</h1> : (
    <div className={CARD}>
      <Logo size={44} />
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">Add your first site</h1>
        <p className="mt-[6px] text-muted">Pick the GitHub repository your website is built from. Pass writes changes there on draft branches, and nothing goes live until you approve it.</p>
      </div>
      <button {...onRest(expectRepos)} onClick={() => ui.setAdding(true)} className={PRIMARY}><Plus />Add site</button>
    </div>
  );
}
