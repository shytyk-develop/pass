import { Avatar } from '../Avatar';

export function PersonMessage({ who, initials, avatar, text, time }: { who: string; initials: string; avatar?: string | null; text: string; time: string }) {
  return (
    <div className="flex gap-[12px]">
      <Avatar src={avatar} initials={initials} />
      <div className="min-w-0">
        <p className="text-[12px] text-muted">{who}<span className="mono ml-[8px] text-[11px] text-subtle">{time}</span></p>
        <div className="mt-[4px] py-[10px] px-[14px] rounded-[4px_14px_14px_14px] bg-surface text-[15px] leading-[22px]">{text}</div>
      </div>
    </div>
  );
}
