import { examplesFor, type Example } from '@/lib/engine/data';
import type { WorkspaceState } from '@/lib/engine/types';
import { api, engine, ui, useWorkspace } from '@/lib/store';
import { ArrowRight, Clock, Dock, Logo, Moon, Palette, Pencil, Plus, Spinner, Tag } from '../icons';

const ICONS: Record<Example['icon'], typeof Pencil> = { pencil: Pencil, moon: Moon, clock: Clock, palette: Palette, tag: Tag, dock: Dock };

const CARD = 'rise p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]';
const PRIMARY = 'self-start h-[40px] px-[16px] rounded-[8px] border-0 bg-accent text-on-accent font-semibold flex items-center gap-[8px]';

/** What the conversation shows before the first message. */
export function EmptyState({ load, hasSite }: { load: WorkspaceState['load']; hasSite: boolean }) {
  if (load === 'loading') {
    return <p role="status" className="py-[12px] flex items-center justify-center gap-[10px] text-muted"><Spinner />Loading…</p>;
  }
  if (load !== 'ready') {
    return (
      <div className={CARD}>
        <p role="alert" className="text-text-2">{load.error}</p>
        <button onClick={() => void api?.load()} className={PRIMARY}>Try again</button>
      </div>
    );
  }
  return hasSite ? <FirstRequest /> : (
    <div className={CARD}>
      <Logo size={44} />
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">Add your first site</h1>
        <p className="mt-[6px] text-muted">Pick the GitHub repository your website is built from. Pass writes changes there on draft branches, and nothing goes live until you approve it.</p>
      </div>
      <button onClick={() => ui.setAdding(true)} className={PRIMARY}><Plus />Add site</button>
    </div>
  );
}

function FirstRequest() {
  const host = useWorkspace((s) => s.siteHost);
  return (
    <div className={CARD}>
      <Logo size={44} />
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">What should change on <span className="break-words">{host}?</span></h1>
        <p className="mt-[6px] text-muted">Write it the way the client would. Pass plans the tasks, agents write the code, you approve the draft.</p>
      </div>
      <div className="flex flex-col gap-[8px]">
        {examplesFor(host).map(({ icon, label, prompt }) => {
          const Icon = ICONS[icon];
          return (
            <button
              key={label} title={prompt} onClick={() => engine.submit(prompt)}
              className="row ease h-[48px] px-[14px] rounded-[10px] border border-line flex items-center gap-[12px] text-left text-[15px]"
              style={{ background: 'var(--bg)' }}
            >
              <span className="w-[26px] h-[26px] rounded-[7px] bg-accent-soft grid place-items-center"><Icon size={13} stroke="#c7c7c7" /></span>
              {label}
              <ArrowRight size={14} stroke="#6b6b6b" className="ml-auto" />
            </button>
          );
        })}
      </div>
    </div>
  );
}
