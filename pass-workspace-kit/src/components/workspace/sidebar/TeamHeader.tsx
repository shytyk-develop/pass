import { ENGINE, TEAM } from '@/lib/config';
import { Logo, UpDown } from '../icons';

/** The demo shows its made-up team. With the real API the person is in AccountRow, at the bottom. */
export function TeamHeader() {
  return (
    <div className="h-[56px] flex-none px-[14px] border-b border-line-soft flex items-center gap-[10px]">
      <span className="flex-none grid place-items-center"><Logo size={24} splashTarget /></span>
      {ENGINE === 'mock' ? (
        <>
          <span className="text-[14px] font-medium whitespace-nowrap">{TEAM.name}</span>
          <span className="h-[20px] px-[7px] rounded-[999px] border border-line text-muted text-[11px] inline-flex items-center">{TEAM.plan}</span>
          <UpDown className="ml-auto flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
        </>
      ) : <span className="text-[14px] font-medium">Pass</span>}
    </div>
  );
}
