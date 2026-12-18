import { engine } from '@/lib/store';
import { Plus } from '../icons';

export function NewRequestButton({ disabled, fg }: { disabled: boolean; fg: string }) {
  return (
    <button
      onClick={() => engine.newSession()} disabled={disabled}
      className="ease row h-[34px] pl-[10px] pr-[8px] rounded-[8px] border border-line flex items-center gap-[8px] text-[13px] text-left"
      style={{ background: 'var(--surface)', color: fg }}
    >
      <Plus />New request
      <span className="mono ml-auto h-[20px] min-w-[20px] px-[5px] rounded-[5px] border border-line text-subtle text-[11px] grid place-items-center">N</span>
    </button>
  );
}
