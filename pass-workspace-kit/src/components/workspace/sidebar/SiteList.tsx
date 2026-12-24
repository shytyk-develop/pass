import { ENGINE } from '@/lib/config';
import { onRest } from '@/lib/hover';
import { expectRepos } from '@/lib/repos';
import { api, ui } from '@/lib/store';
import { Plus, Spinner, Trash } from '../icons';
import { SiteIcon } from '../SiteIcon';

type Site = { id: string; name: string; initial: string; icon: string | null; active: boolean; working: boolean; waiting: boolean; status: string };

const ROW = 'relative w-full h-[36px] px-[8px] rounded-[8px] flex items-center gap-[10px] text-[13px]';

export function SiteList({ sites, loading }: { sites: Site[]; loading: boolean }) {
  return (
    <>
      <div className="mt-[18px] h-[32px] pl-[8px] flex items-center justify-between text-[12px] text-subtle">
        Sites
        {ENGINE === 'api' && sites.length > 0 && (
          <button {...onRest(expectRepos)} onClick={() => ui.setAdding(true)} title="Add site" aria-label="Add site" className="nav-row w-[30px] h-[28px] rounded-[8px] border-0 bg-transparent text-muted grid place-items-center"><Plus size={14} /></button>
        )}
      </div>
      <div className="flex flex-col gap-[2px]">
        {sites.map((st) => <Row key={st.id} site={st} />)}
      </div>
      {ENGINE === 'api' && !sites.length && !loading && (
        <button {...onRest(expectRepos)} onClick={() => ui.setAdding(true)} className={ROW + ' nav-row border-0 text-left bg-transparent'}>
          <span className="w-[20px] h-[20px] flex-none grid place-items-center"><Plus size={14} /></span>Add site
        </button>
      )}
    </>
  );
}

function Row({ site: st }: { site: Site }) {
  const look = `${ROW} ${st.active ? 'bg-surface-2 text-text' : 'bg-transparent text-muted'}`;
  const inside = (
    <>
      <SiteIcon src={st.icon} initial={st.initial} />
      <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis">{st.name}</span>
      {/* The bin takes this place while the pointer or the keyboard is on the row. */}
      {(st.working || st.waiting) && (
        <span title={st.status} className="w-[13px] flex-none grid place-items-center group-hover:invisible group-has-[:focus-visible]:invisible">
          {st.working ? <Spinner size={13} /> : <span className="w-[7px] h-[7px] rounded-full bg-text" />}
          <span className="sr-only">{st.status}</span>
        </span>
      )}
    </>
  );
  if (ENGINE === 'mock') return <div className={look}>{inside}</div>;
  return (
    <div className="group relative">
      <button title={st.name} aria-current={st.active} onClick={() => void api?.openSite(st.id)} {...onRest(() => api?.expectSite(st.id))} className={`${look} nav-row border-0 text-left group-hover:pr-[34px] group-has-[:focus-visible]:pr-[34px] [@media(hover:none)]:pr-[34px]`}>
        {inside}
      </button>
      <button
        onClick={() => ui.setRemoving(st.id)} title="Remove site" aria-label={'Remove ' + st.name}
        className="ease absolute right-0 top-[4px] w-[30px] h-[28px] rounded-[8px] border-0 bg-transparent text-subtle hover:text-danger grid place-items-center opacity-0 group-hover:opacity-100 group-has-[:focus-visible]:opacity-100 [@media(hover:none)]:opacity-100"
      >
        <Trash size={14} />
      </button>
    </div>
  );
}
