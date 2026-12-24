'use client';
import { useView } from '@/lib/view';
import { sidebarView } from '@/lib/view/sidebar';
import { AccountRow } from './AccountRow';
import { NewRequestButton } from './NewRequestButton';
import { RequestHistory } from './RequestHistory';
import { RequestSearch } from './RequestSearch';
import { SiteList } from './SiteList';
import { TeamHeader } from './TeamHeader';

export function Sidebar() {
  const v = useView(sidebarView);
  return (
    <nav aria-label="Workspace" className="w-[232px] flex-none bg-bg border-r border-line-soft flex flex-col min-h-0">
      <TeamHeader />
      <div className="flex-none pt-[12px] px-[12px] pb-[6px] flex flex-col gap-[8px]">
        <NewRequestButton disabled={v.cantStart} fg={v.newFg} />
        <RequestSearch value={v.navQ} />
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto pt-[6px] px-[12px] pb-[12px]">
        <SiteList sites={v.sites} />
        <RequestHistory history={v.history} empty={v.noHistory} loading={v.loading} siteName={v.siteName} navQ={v.navQ} />
      </div>
      <AccountRow />
    </nav>
  );
}
