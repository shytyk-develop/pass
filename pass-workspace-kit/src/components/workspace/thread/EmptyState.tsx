import { SITE } from '@/lib/config';
import { Logo } from '../icons';

export function EmptyState() {
  return (
    <div className="rise p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]">
      <span className="w-[44px] h-[44px] rounded-[12px] bg-accent grid place-items-center"><Logo w={22} h={15} /></span>
      <div>
        <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">What should change on <span className="whitespace-nowrap">{SITE.host}?</span></h1>
        <p className="mt-[6px] text-muted">Write it the way the client would. Pass plans the tasks, agents write the code, you approve the draft.</p>
      </div>
    </div>
  );
}
