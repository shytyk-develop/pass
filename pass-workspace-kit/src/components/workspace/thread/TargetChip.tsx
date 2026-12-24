import { ui } from '@/lib/store';
import type { TargetVM } from '@/lib/view/composer';
import { Close } from '../icons';

/** Where the message goes. From a draft, the cross leads to a new request. */
export function TargetChip({ target }: { target: TargetVM }) {
  return (
    <span className="mono h-[24px] min-w-0 px-[8px] rounded-[6px] bg-surface-2 text-muted text-[11px] inline-flex items-center">
      <span className="truncate">{target.label}</span>
      {target.leave && (
        <button
          type="button" onClick={() => ui.leaveDraft()} aria-label={target.leave} title={target.leave}
          className="ease flex-none w-[24px] h-[24px] -mr-[8px] ml-[1px] rounded-[6px] border-0 bg-transparent hover:bg-line hover:text-text grid place-items-center"
        >
          <Close size={11} />
        </button>
      )}
    </span>
  );
}
