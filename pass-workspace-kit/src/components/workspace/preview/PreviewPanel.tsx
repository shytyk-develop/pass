'use client';
import { ENGINE } from '@/lib/config';
import { useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { previewView, topBarView } from '@/lib/view/preview';
import { PageBones, Veil } from '../Veil';
import { CafeSite } from './CafeSite';
import { DOCK_ROOM, DockBar } from './Dock';
import { PreviewTopBar } from './PreviewTopBar';
import { SitePreview } from './SitePreview';

export function PreviewPanel() {
  const siteId = useWorkspace((s) => s.siteId);
  const turning = useWorkspace((s) => s.turning);
  const covered = useWorkspace((s) => s.panel !== null);
  const v = useView((s, d) => ({ top: topBarView(s, d), pv: previewView(s, d).pv }));
  return (
    <section aria-label="Site" className="flex-1 min-w-0 flex flex-col min-h-0 bg-bg">
      <PreviewTopBar v={v.top} turning={turning} />
      <div className="flex-1 min-h-0 relative" style={{ container: 'dock / size' }}>
        {/* The bar's room is kept free, so it covers nothing. An open window lies over this without touching its size. */}
        <div className="absolute inset-x-0 top-0 pt-[16px] px-[16px]" style={{ bottom: DOCK_ROOM }} inert={covered}>
          {ENGINE === 'mock' ? <CafeSite /> : <SitePreview pv={v.pv} />}
          <Veil on={turning} className="inset-x-[16px] top-[16px] bottom-0 rounded-[12px] !bg-surface shadow-[0_0_0_1px_var(--line)]"><PageBones /></Veil>
        </div>
        {/* Another site's bar is another bar: its words do not turn into these. */}
        <DockBar key={siteId} />
      </div>
    </section>
  );
}
