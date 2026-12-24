import { ui } from '@/lib/store';
import type { topBarView } from '@/lib/view/preview';
import { Lock } from '../icons';

type TopBarVM = ReturnType<typeof topBarView>;

const seg = 'ease h-[28px] px-[12px] rounded-[6px] border-0 text-[13px]';
const count = 'mono min-w-[18px] h-[18px] px-[5px] rounded-[999px] bg-surface-2 text-[11px] grid place-items-center';

function Tabs({ v }: { v: TopBarVM }) {
  return (
    <div className="flex p-[3px] rounded-[9px] bg-surface border border-line-soft">
      <button onClick={() => ui.setTab('preview')} className={seg} style={{ background: v.tabPreview.bg, color: v.tabPreview.fg }}>Preview</button>
      <button onClick={() => ui.setTab('changes')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.tabChanges.bg, color: v.tabChanges.fg }}>
        Changes<span className={count}>{v.changesCount}</span>
      </button>
      <button onClick={() => ui.setTab('logs')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.tabLogs.bg, color: v.tabLogs.fg }}>
        Logs
        {v.logStreaming
          ? <span className="pulse w-[7px] h-[7px] rounded-full bg-accent" />
          : <span className={count}>{v.logTotal}</span>}
      </button>
    </div>
  );
}

function UrlPill({ url }: { url: string }) {
  return (
    <span className="mono mx-auto h-[28px] min-w-[240px] px-[12px] rounded-[8px] bg-surface border border-line-soft inline-flex items-center justify-center gap-[6px] text-[12px] text-muted">
      {url && <Lock />}{url || '—'}
    </span>
  );
}

function ModeToggle({ v }: { v: TopBarVM }) {
  return (
    <div className="flex p-[3px] rounded-[9px] bg-surface border border-line-soft">
      <button onClick={() => ui.setMode('live')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.liveBg, color: v.liveFg }}>
        <span className="w-[6px] h-[6px] rounded-full bg-ok" />Live
      </button>
      <button onClick={() => ui.setMode('draft')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.draftBg, color: v.draftFg }}>
        <span className="w-[6px] h-[6px] rounded-full bg-accent" />Draft
      </button>
    </div>
  );
}

export function PreviewTopBar({ v }: { v: TopBarVM }) {
  return (
    <div className="h-[56px] flex-none px-[18px] bg-bg border-b border-line-soft flex items-center gap-[12px]">
      <Tabs v={v} />
      <UrlPill url={v.url} />
      <ModeToggle v={v} />
    </div>
  );
}
