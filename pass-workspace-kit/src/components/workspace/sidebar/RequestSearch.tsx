import { bindSearch } from '@/lib/focus';
import { ui } from '@/lib/store';
import { Search } from '../icons';

export function RequestSearch({ value }: { value: string }) {
  return (
    <label className="h-[34px] pl-[10px] pr-[8px] rounded-[8px] border border-line-soft flex items-center gap-[8px]">
      <Search size={13} className="flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
      <input
        ref={bindSearch}
        aria-label="Search requests" value={value} onChange={(e) => ui.setNavQ(e.target.value)} placeholder="Search requests"
        onKeyDown={(e) => { if (e.key === 'Escape') { ui.setNavQ(''); e.currentTarget.blur(); } }}
        className="flex-1 min-w-0 h-[30px] border-0 bg-transparent outline-none text-text text-[13px]"
      />
      <span className="mono h-[20px] min-w-[20px] px-[5px] rounded-[5px] border border-line text-subtle text-[11px] grid place-items-center">⌘K</span>
    </label>
  );
}
