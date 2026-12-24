import { ENGINE, TEAM } from '@/lib/config';
import { Logo } from '../icons';

/** The demo shows its made-up team. With the real API the person is in AccountRow, at the bottom. */
export function TeamHeader() {
  return (
    <div className="h-[56px] flex-none pl-[18px] pr-[20px] flex items-center gap-[8px]">
      <span className="flex-none grid place-items-center"><Logo size={24} splashTarget /></span>
      <span className="min-w-0 text-[14px] font-medium whitespace-nowrap overflow-hidden text-ellipsis">{ENGINE === 'mock' ? TEAM.name : 'Pass'}</span>
      {ENGINE === 'mock' && <span className="ml-auto flex-none text-subtle text-[12px]">{TEAM.plan}</span>}
    </div>
  );
}
