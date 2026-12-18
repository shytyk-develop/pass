import { Spinner } from '../icons';

type Site = { id?: string; name: string; initial: string; bg: string; fg: string; working: boolean; idle: boolean; dot: string; status: string };

export function SiteList({ sites }: { sites: Site[] }) {
  return (
    <>
      <p className="h-[28px] px-[8px] flex items-center text-[12px] text-subtle">Sites</p>
      {sites.map((st) => (
        <div key={st.id || st.name} className="ease h-[34px] px-[8px] rounded-[7px] flex items-center gap-[10px] text-[13px]" style={{ background: st.bg, color: st.fg }}>
          <span className="w-[18px] h-[18px] flex-none rounded-[5px] bg-surface-2 border border-line text-text-2 grid place-items-center text-[10px] font-semibold">{st.initial}</span>
          <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis">{st.name}</span>
          {st.working && <Spinner size={13} />}
          {st.idle && <span title={st.status} className="w-[7px] h-[7px] flex-none rounded-full" style={{ background: st.dot }} />}
        </div>
      ))}
    </>
  );
}
