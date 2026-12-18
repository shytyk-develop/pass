import { Logo, UpDown } from '../icons';

export function TeamHeader() {
  return (
    <div className="h-[56px] flex-none px-[14px] border-b border-line-soft flex items-center gap-[10px]">
      <span className="flex-none grid place-items-center"><Logo size={24} /></span>
      <span className="text-[14px] font-medium whitespace-nowrap">Yan’s studio</span>
      <span className="h-[20px] px-[7px] rounded-[999px] border border-line text-muted text-[11px] inline-flex items-center">Hobby</span>
      <UpDown className="ml-auto flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
    </div>
  );
}
