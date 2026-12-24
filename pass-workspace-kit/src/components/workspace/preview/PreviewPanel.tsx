'use client';
import { ENGINE } from '@/lib/config';
import { useView } from '@/lib/view';
import { barView } from '@/lib/view/bar';
import { logLines, logsView } from '@/lib/view/logs';
import { diffsView, previewView, topBarView } from '@/lib/view/preview';
import { bindPreviewScroll } from '@/lib/focus';
import { useWorkspace } from '@/lib/store';
import { AgentCard } from './AgentCard';
import { BottomBar } from './BottomBar';
import { CafeSite } from './CafeSite';
import { SitePreview } from './SitePreview';
import { ChangesTab } from './ChangesTab';
import { ChecksCard } from './ChecksCard';
import { DeploymentsCard } from './DeploymentsCard';
import { LogsTab } from './LogsTab';
import { PreviewTopBar } from './PreviewTopBar';

export function PreviewPanel() {
  const tab = useWorkspace((s) => s.tab);
  const site = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId));
  const v = useView((s, d) => {
    const diffs = diffsView(d);
    return {
      top: topBarView(s, d, diffs.length, logLines(s).length),
      preview: previewView(s, d),
      diffs,
      logs: s.tab === 'logs' ? logsView(s, d) : null,
      bar: barView(s, d),
    };
  });
  const p = v.preview;
  return (
    <section className="flex-1 min-w-0 flex flex-col min-h-0 bg-bg">
      <PreviewTopBar v={v.top} />
      <div ref={bindPreviewScroll} className="flex-1 min-h-0 overflow-y-auto p-[24px] relative">
        {tab === 'preview' && (
          <div className="max-w-[860px] mx-auto">
            {ENGINE === 'mock' ? <CafeSite /> : <SitePreview pv={p.pv} />}
            <p className="mt-[12px] text-center text-[13px] text-muted">{p.pv.caption}</p>
            <div className="mt-[22px] grid grid-cols-[repeat(auto-fit,minmax(min(320px,100%),1fr))] gap-[14px] items-start">
              {site && <AgentCard key={site.id} site={site} />}
              <ChecksCard checks={p.checks} checksFor={p.checksFor} checksColor={p.checksColor} />
              <DeploymentsCard deploys={p.deploys} host={p.host} />
            </div>
          </div>
        )}
        {tab === 'changes' && <ChangesTab diffs={v.diffs} />}
        {tab === 'logs' && v.logs && <LogsTab v={v.logs} />}
      </div>
      <BottomBar bar={v.bar} />
    </section>
  );
}
