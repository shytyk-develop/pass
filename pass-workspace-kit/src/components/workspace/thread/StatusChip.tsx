import { Spinner } from '../icons';

export type ChipVM = { text: string; color: string; border: string; spin: boolean; dot: boolean };

export function StatusChip({ chip }: { chip: ChipVM }) {
  return (
    <span
      className="ease ml-auto h-[26px] px-[10px] rounded-[999px] border inline-flex items-center gap-[8px] text-[12px] whitespace-nowrap"
      style={{ borderColor: chip.border, color: chip.color }}
    >
      {chip.spin && <Spinner size={12} current />}
      {chip.dot && <span className="w-[7px] h-[7px] rounded-full" style={{ background: chip.color }} />}
      {chip.text}
    </span>
  );
}
