import { engine } from '@/lib/store';
import { Plus } from '../icons';

export function NewRequestButton({ disabled }: { disabled: boolean }) {
  return (
    <button
      onClick={() => engine.newSession()} disabled={disabled}
      className="nav-new w-full h-[36px] pl-[7px] pr-[11px] rounded-[9px] flex items-center gap-[10px] text-[13px] font-medium text-left"
    >
      <span className="w-[20px] flex-none grid place-items-center"><Plus size={14} /></span>New request
      <span className="mono ml-auto text-subtle text-[11px] font-normal">N</span>
    </button>
  );
}
