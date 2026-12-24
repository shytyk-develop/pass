import { ENGINE } from '@/lib/config';
import { api, ui } from '@/lib/store';
import { Plus, Spinner } from '../icons';

type Site = { id: string; name: string; initial: string; active: boolean; bg: string; fg: string; working: boolean; idle: boolean; dot: string; status: string };

const ROW = 'ease h-[34px] px-[8px] rounded-[7px] flex items-center gap-[10px] text-[13px]';

export function SiteList({ sites }: { sites: Site[] }) {
  return (
    <>
      <p className="h-[28px] px-[8px] flex items-center text-[12px] text-subtle">Sites</p>
      {sites.map((st) => {
        const inside = (
          <>
            <span className="w-[18px] h-[18px] flex-none rounded-[5px] bg-surface-2 border border-line text-text-2 grid place-items-center text-[10px] font-semibold">{st.initial}</span>
            <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis">{st.name}</span>
            {st.working && <Spinner size={13} />}
            {/* Only the open site's state is known; the demo draws one for each. */}
            {st.idle && (st.active || ENGINE === 'mock') && <span title={st.status} className="w-[7px] h-[7px] flex-none rounded-full" style={{ background: st.dot }} />}
          </>
        );
        const colors = { background: st.bg, color: st.fg };
        return ENGINE === 'mock'
          ? <div key={st.id} className={ROW} style={colors}>{inside}</div>
          : (
            <button key={st.id} title={st.name} aria-current={st.active} onClick={() => void api?.openSite(st.id)} className={ROW + ' row w-full border-0 text-left'} style={colors}>
              {inside}
            </button>
          );
      })}
      {ENGINE === 'api' && (
        <button onClick={() => ui.setAdding(true)} className={ROW + ' row w-full border-0 text-left text-muted bg-transparent'}>
          <span className="w-[18px] h-[18px] flex-none grid place-items-center"><Plus size={13} /></span>Add site
        </button>
      )}
    </>
  );
}
