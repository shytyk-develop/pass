import { UpDown } from '../icons';

export function UserRow() {
  return (
    <div className="flex-none h-[60px] px-[14px] border-t border-line-soft flex items-center gap-[10px]">
      <span className="w-[30px] h-[30px] flex-none rounded-full bg-surface-2 border border-line grid place-items-center text-[11px]">YS</span>
      <span className="min-w-0">
        <span className="block text-[13px] leading-[18px]">Yan Shytyk</span>
        <span className="block text-[12px] leading-[16px] text-muted">Owner</span>
      </span>
      <UpDown className="ml-auto flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
    </div>
  );
}
