export function PersonMessage({ who, initials, text, time }: { who: string; initials: string; text: string; time: string }) {
  return (
    <div className="flex gap-[12px]">
      <span className="w-[28px] h-[28px] flex-none rounded-full bg-surface-2 border border-line grid place-items-center text-[10px]">{initials}</span>
      <div className="min-w-0">
        <p className="text-[12px] text-muted">{who}<span className="mono ml-[8px] text-[11px] text-subtle">{time}</span></p>
        <div className="mt-[4px] py-[10px] px-[14px] rounded-[4px_14px_14px_14px] bg-surface text-[15px] leading-[22px]">{text}</div>
      </div>
    </div>
  );
}
