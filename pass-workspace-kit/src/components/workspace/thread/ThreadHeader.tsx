import { StatusChip, type ChipVM } from './StatusChip';

export function ThreadHeader({ title, chip, host }: { title: string; chip: ChipVM; host: string }) {
  return (
    <div className="h-[56px] flex-none px-[18px] bg-bg border-b border-line-soft flex items-center gap-[10px]">
      <span className="min-w-0 text-[15px] font-medium whitespace-nowrap overflow-hidden text-ellipsis">{title}</span>
      <span className="mono text-[12px] text-muted whitespace-nowrap">{host}</span>
      <StatusChip chip={chip} />
    </div>
  );
}
