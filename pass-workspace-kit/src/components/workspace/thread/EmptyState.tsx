import type { ReactNode } from 'react';
import { SITE } from '@/lib/config';
import { EXAMPLES } from '@/lib/engine/data';
import { engine } from '@/lib/store';
import { ArrowRight, Clock, Logo, Moon, Pencil } from '../icons';

const ICONS: ReactNode[] = [
  <Pencil key="0" size={13} stroke="#c7c7c7" />,
  <Moon key="1" size={13} stroke="#c7c7c7" />,
  <Clock key="2" size={13} stroke="#c7c7c7" />,
];

export function EmptyState() {
  return (
    <div className="rise p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]">
      <span className="w-[44px] h-[44px] rounded-[12px] bg-accent grid place-items-center"><Logo w={22} h={15} /></span>
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">What should change on <span className="whitespace-nowrap">{SITE.host}?</span></h1>
        <p className="mt-[6px] text-muted">Write it the way the client would. Pass plans the tasks, agents write the code, you approve the draft.</p>
      </div>
      <div className="flex flex-col gap-[8px]">
        {EXAMPLES.map((text, i) => (
          <button
            key={text} onClick={() => engine.submit(text)}
            className="row ease h-[48px] px-[14px] rounded-[10px] border border-line flex items-center gap-[12px] text-left text-[15px]"
            style={{ background: 'var(--bg)' }}
          >
            <span className="w-[26px] h-[26px] rounded-[7px] bg-accent-soft grid place-items-center">{ICONS[i]}</span>
            {text}
            <ArrowRight size={14} stroke="#6b6b6b" className="ml-auto" />
          </button>
        ))}
      </div>
    </div>
  );
}
