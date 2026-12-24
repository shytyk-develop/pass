import { ui } from '@/lib/store';
import type { topBarView } from '@/lib/view/preview';
import { ArrowUpRight, Lock } from '../icons';
import { Bone, Veil } from '../Veil';

type TopBarVM = ReturnType<typeof topBarView>;

const seg = 'ease h-[28px] px-[12px] rounded-[6px] border-0 text-[13px] whitespace-nowrap';

function ModeToggle({ v }: { v: TopBarVM }) {
  return (
    <div className="flex-none flex p-[3px] rounded-[9px] bg-surface border border-line-soft">
      <button aria-pressed={!v.draft} onClick={() => ui.setMode('live')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.liveBg, color: v.liveFg }}>
        <span className="block w-[6px] h-[6px] rounded-full bg-ok" />Live
      </button>
      <button aria-pressed={v.draft} onClick={() => ui.setMode('draft')} className={seg + ' flex items-center gap-[6px]'} style={{ background: v.draftBg, color: v.draftFg }}>
        <span className="block w-[6px] h-[6px] rounded-full bg-accent" />Draft
      </button>
    </div>
  );
}

/** The address, with a way to open it in a tab of its own. */
function Address({ v }: { v: TopBarVM }) {
  return (
    <span className="mono ml-auto min-w-0 h-[34px] rounded-[9px] bg-surface border border-line-soft flex items-center text-[12px] text-muted">
      <span className={'min-w-0 pl-[11px] flex items-center gap-[6px] ' + (v.href ? 'pr-[4px]' : 'pr-[11px]')}><span className="flex-none flex"><Lock /></span><span className="truncate">{v.url}</span></span>
      {v.href && (
        <a href={v.href} target="_blank" rel="noopener noreferrer" title="Open in new tab" aria-label={'Open the ' + (v.draftOn ? 'draft' : 'live site') + ' in new tab'} className="row ease flex-none mr-[2px] w-[28px] h-[28px] rounded-[7px] grid place-items-center hover:text-text">
          <ArrowUpRight size={14} />
        </a>
      )}
    </span>
  );
}

/** Which site is on screen, and next to it what that means; its address is on the right. */
export function PreviewTopBar({ v, turning }: { v: TopBarVM; turning: boolean }) {
  return (
    <div className="@container relative flex-none bg-bg border-b border-line-soft">
      <div className="h-[55px] px-[16px] flex items-center gap-[12px]">
        <ModeToggle v={v} />
        {v.note && <span className="hidden @min-[480px]:block flex-none text-[13px] text-muted whitespace-nowrap">{v.note}</span>}
        {v.url && <Address v={v} />}
      </div>
      <Veil on={turning} className="right-0 top-0 bottom-px w-[45%]"><div className="h-full pr-[16px] flex items-center justify-end"><Bone w={160} h={34} className="!rounded-[9px]" /></div></Veil>
    </div>
  );
}
