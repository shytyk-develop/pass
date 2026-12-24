'use client';
import { useView } from '@/lib/view';
import { sidebarView } from '@/lib/view/sidebar';
import { HistoryBones, Veil } from '../Veil';
import { AccountRow } from './AccountRow';
import { NewRequestButton } from './NewRequestButton';
import { RequestHistory } from './RequestHistory';
import { RequestSearch } from './RequestSearch';
import { SiteList } from './SiteList';
import { TeamHeader } from './TeamHeader';

/** Two lines hold it together: pictures are centered 30 px from the left, names start at 50. */
export function Sidebar() {
  const v = useView(sidebarView);
  return (
    <nav aria-label="Workspace" className="w-[232px] flex-none bg-bg border-r border-line-soft flex flex-col min-h-0">
      <TeamHeader />
      <div className="flex-none pt-[4px] px-[12px]"><NewRequestButton disabled={v.cantStart} /></div>
      <div className="nav-scroll flex-1 min-h-0 overflow-y-auto px-[12px] pb-[24px]">
        <SiteList sites={v.sites} loading={v.loading} />
        {v.sites.length > 0 && (
          <>
            <RequestSearch value={v.navQ} />
            <div className="relative min-h-[136px]">
              <RequestHistory key={v.siteId} history={v.history} loading={v.loading} navQ={v.navQ} />
              <Veil on={v.turning}><HistoryBones /></Veil>
            </div>
          </>
        )}
      </div>
      <AccountRow />
    </nav>
  );
}
