import { SITE } from '@/lib/config';
import { EXAMPLES, type Example } from '@/lib/engine/data';
import { engine } from '@/lib/store';
import { ArrowRight, Clock, Dock, Logo, Moon, Palette, Pencil, Tag } from '../icons';

const ICONS: Record<Example['icon'], typeof Pencil> = { pencil: Pencil, moon: Moon, clock: Clock, palette: Palette, tag: Tag, dock: Dock };

export function EmptyState() {
  return (
    <div className="rise p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]">
      <Logo size={44} />
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">What should change on <span className="whitespace-nowrap">{SITE.host}?</span></h1>
        <p className="mt-[6px] text-muted">Write it the way the client would. Pass plans the tasks, agents write the code, you approve the draft.</p>
      </div>
      <div className="flex flex-col gap-[8px]">
        {EXAMPLES.map(({ icon, label, prompt }) => {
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
