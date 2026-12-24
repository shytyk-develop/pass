import { bindSearch } from '@/lib/focus';
import { ui } from '@/lib/store';
import { Close, Search } from '../icons';

/** The line above the requests. The search is folded into its magnifier and opens over the whole line. */
export function RequestSearch({ value }: { value: string }) {
  return (
    <div className="find-line sticky top-0 z-10 mt-[10px] h-[42px] pt-[8px] pb-[2px] bg-bg">
      <div className="relative h-[32px] flex items-center">
        <span className="find-name pl-[8px] text-[12px] text-subtle">Requests</span>
        <label data-on={!!value} title="Search requests · ⌘K" className="find absolute right-0 top-[2px] h-[28px] rounded-[8px] flex items-center overflow-hidden text-muted">
          <span className="w-[30px] h-[28px] flex-none grid place-items-center"><Search size={13} /></span>
          <input
            ref={bindSearch}
            aria-label="Search requests" value={value} onChange={(e) => ui.setNavQ(e.target.value)} placeholder="Search requests"
            onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); ui.setNavQ(''); e.currentTarget.blur(); } }}
            className="flex-1 min-w-0 h-[28px] p-0 border-0 bg-transparent outline-none text-text text-[13px]"
          />
          {value && (
            <button type="button" onClick={() => ui.setNavQ('')} title="Clear" aria-label="Clear the search" className="w-[30px] h-[28px] flex-none border-0 bg-transparent text-muted hover:text-text grid place-items-center"><Close size={11} /></button>
          )}
        </label>
      </div>
    </div>
  );
}
