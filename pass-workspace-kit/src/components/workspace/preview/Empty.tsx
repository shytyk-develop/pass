import type { ComponentProps, CSSProperties, ReactNode } from 'react';
import { Check, Container, FileDiff, Globe } from '../icons';

// The stack is 208 wide and 88 high: two cards look out from behind the front one, by 12 each.
const BACK = 'absolute rounded-t-[10px] border border-b-0 ';

const Bar = ({ w, h = 8, className = 'bg-[#1e1e1e]' }: { w: number | string; h?: number; className?: string }) => <span className={'block flex-none rounded-[4px] ' + className} style={{ width: w, height: h }} />;
const Tile = ({ children }: { children: ReactNode }) => <span className="w-[32px] h-[32px] flex-none rounded-[5px] bg-[#1e1e1e] text-[#6b6b6b] grid place-items-center">{children}</span>;

/** What each window will have in it, before it is there. */
const INSIDE = {
  changes: (
    <div className="h-full px-[16px] flex items-center gap-[12px]">
      <Tile><FileDiff size={16} /></Tile>
      <span className="flex flex-col gap-[6px]"><Bar w={64} className="bg-danger/20" /><Bar w={98} h={10} className="bg-ok/20" /></span>
    </div>
  ),
  preview: (
    <div className="h-full flex flex-col">
      <span className="h-[16px] flex-none px-[10px] border-b border-[#1e1e1e] flex items-center gap-[4px]">{[0, 1, 2].map((i) => <span key={i} className="w-[4px] h-[4px] rounded-full bg-[#333]" />)}</span>
      <span className="flex-1 px-[16px] flex items-center justify-between">
        <span className="flex flex-col gap-[6px]"><Bar w={84} h={10} /><Bar w={56} h={6} className="bg-[#161616]" /></span>
        <Bar w={56} h={28} />
      </span>
    </div>
  ),
  deploys: (
    <div className="h-full px-[16px] flex items-center gap-[12px]">
      <Tile><Container size={16} /></Tile>
      <span className="flex flex-col gap-[6px]"><Bar w={80} h={10} /><Bar w={52} className="bg-[#161616]" /></span>
      <span className="ml-auto"><Bar w={20} h={10} /></span>
    </div>
  ),
  logs: (
    <div className="h-full px-[16px] flex flex-col justify-center gap-[7px]">
      {[118, 84, 102].map((w) => <span key={w} className="flex gap-[12px]"><Bar w={24} h={6} className="bg-[#161616]" /><Bar w={w} h={6} /></span>)}
    </div>
  ),
  geo: (
    <div className="h-full px-[16px] flex items-center gap-[12px]">
      <Tile><Globe size={16} /></Tile>
      <span className="flex flex-col gap-[6px]">
        {[88, 64].map((w) => <span key={w} className="flex items-center gap-[8px]"><Check size={10} sw={3} className="text-ok/40" /><Bar w={w} /></span>)}
      </span>
    </div>
  ),
};

/** A logo stands without the cards, in the middle of where the front one is. */
const Picture = ({ of }: { of: keyof typeof INSIDE | { logo: ReactNode } }) => (
  <div data-slot="empty-media" aria-hidden="true" className="relative flex-none w-[208px] h-[88px] mb-[32px]">
    {typeof of === 'object' ? <div className="absolute inset-x-0 bottom-0 h-[64px] grid place-items-center">{of.logo}</div> : (
      <>
        <div className={BACK + 'inset-x-[24px] top-0 h-[24px] border-[#1c1c1c] bg-[#101010]'} />
        <div className={BACK + 'inset-x-[12px] top-[12px] h-[12px] border-[#232323] bg-white/[.03]'} />
        <div className="absolute inset-x-0 bottom-0 h-[64px] rounded-[10px] border border-line overflow-hidden [mask-image:linear-gradient(#000_55%,rgba(0,0,0,.4))]">{INSIDE[of]}</div>
      </>
    )}
  </div>
);

/** From the middle of the window up to the picture, so that the picture, the title and one line under it are in the middle together. */
const HALF = 86;

/** The exception: much to read under the logo, so all of it together is in the middle of the window, not the logo's own height. */
export function Centered({ logo, title, children, below, foot }: { logo: ReactNode; title: ReactNode; children: ReactNode; below?: ReactNode; foot?: ReactNode }) {
  return (
    <div className="absolute inset-0 overflow-y-auto overflow-x-hidden overscroll-contain">
      <div className="@container min-h-full px-[16px] @min-[540px]/dock:px-[24px] py-[24px] grid grid-cols-1 grid-rows-[1fr_auto_1fr] justify-items-center">
        <div data-slot="centered" className="row-start-2 w-full max-w-[440px] flex flex-col items-center">
          <div aria-hidden="true" className="mb-[24px]">{logo}</div>
          <h2 className="text-center text-balance text-[20px] leading-[28px] font-semibold [overflow-wrap:anywhere]">{title}</h2>
          <div className="mt-[8px] w-full flex flex-col items-center gap-[16px] text-[14px] leading-[20px] text-muted">{children}</div>
        </div>
        {(below || foot) && (
          <div className="row-start-3 w-full max-w-[832px] flex flex-col">
            {below && <div className="mt-[40px]">{below}</div>}
            {foot && <div className="mt-auto pt-[32px]">{foot}</div>}
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * A window with nothing to show yet. The picture and the title are at the same height in every window, however much is
 * said below them, so nothing jumps from one window to the next. `foot` is at the bottom of the window.
 */
export function Empty({ picture, title, children, action, below, foot }: {
  picture: ComponentProps<typeof Picture>['of']; title: ReactNode; children?: ReactNode; action?: ReactNode; below?: ReactNode; foot?: ReactNode;
}) {
  return (
    <div className="absolute inset-0 overflow-y-auto overflow-x-hidden overscroll-contain">
      <div
        className="@container min-h-full px-[16px] @min-[540px]/dock:px-[24px] pb-[24px] flex flex-col items-center"
        style={{ paddingTop: `max(64px, calc(var(--window) / 2 - ${HALF}px))` } as CSSProperties}
      >
        <Picture of={picture} />
        <h2 data-slot="empty-title" className="max-w-[440px] text-center text-balance text-[20px] leading-[28px] font-semibold [overflow-wrap:anywhere]">{title}</h2>
        {children && <div data-slot="empty-description" className="mt-[4px] max-w-[384px] text-center text-balance text-[14px] leading-[20px] text-muted [overflow-wrap:anywhere]">{children}</div>}
        {action && <div className={(children ? 'mt-[24px]' : 'mt-[4px]') + ' w-full max-w-[440px] flex flex-col items-center gap-[16px] text-[14px] leading-[20px] text-muted'}>{action}</div>}
        {below && <div className="mt-[40px] w-full max-w-[832px]">{below}</div>}
        {foot && <div className="mt-auto pt-[32px] w-full max-w-[832px]">{foot}</div>}
      </div>
    </div>
  );
}
