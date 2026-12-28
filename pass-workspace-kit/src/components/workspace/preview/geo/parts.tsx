import type { ReactNode } from 'react';
import { hostOf, short } from '@/lib/view/acts';

/** The distance from the edges, and that of what is inside a row: under its name. */
export const SIDE = 'px-[16px] @min-[520px]/dock:px-[28px]';
export const INDENT = 'pl-[42px] pr-[16px] @min-[520px]/dock:pl-[54px] @min-[520px]/dock:pr-[28px]';
export const FIELD = 'w-full h-[40px] px-[12px] rounded-[10px] border border-line bg-bg text-text text-[14px] outline-none focus:border-accent-line';
export const TEXT_BUTTON = 'ease border-0 bg-transparent p-0 text-[13px] leading-[20px] font-medium text-text rounded-[4px] hover:text-white';
/** The button that goes on, and what it looks like while it can't. */
export const MAIN = 'ease h-[36px] px-[14px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold whitespace-nowrap aria-disabled:bg-surface-2 aria-disabled:text-muted aria-disabled:cursor-default';

/** An address that a stranger's page or an agent has given: only http leads anywhere, and it says where to. */
export const Source = ({ url, children }: { url: string; children?: ReactNode }) => (/^https?:\/\//.test(url)
  ? <a href={url} title={url} target="_blank" rel="noopener noreferrer" className="geo-link text-text [overflow-wrap:anywhere]">{children ?? short(url)}</a> : <>{children ?? url}</>);
export const Host = ({ url }: { url: string }) => <Source url={url}>{hostOf(url)}</Source>;

/** What it is about on the left, and what there is to say on the right. In a narrow window one is under the other. */
export const Said = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="grid grid-cols-1 @min-[520px]/dock:grid-cols-[108px_minmax(0,1fr)] gap-x-[12px]">
    <dt className="text-subtle">{k}</dt>
    <dd className="m-0 max-w-[600px] text-text-2 [overflow-wrap:anywhere]">{children}</dd>
  </div>
);
export const List = ({ children }: { children: ReactNode }) => <dl className="m-0 flex flex-col gap-[8px] text-[13px] leading-[20px]">{children}</dl>;
/** What is good to know, at the end of a row. */
export const Note = ({ children }: { children: ReactNode }) => <p className={INDENT + ' text-[13px] leading-[20px] text-subtle [overflow-wrap:anywhere]'}>{children}</p>;

/** The name of a picture, and its result at the end of the line. */
export const Title = ({ right, children }: { right?: ReactNode; children: ReactNode }) => (
  <h4 className="m-0 mb-[12px] flex items-baseline justify-between gap-[16px] text-[14px] leading-[20px] font-medium text-text"><span className="min-w-0 truncate">{children}</span><span className="flex-none text-[13px] font-normal text-muted tabular-nums">{right}</span></h4>
);
/** One piece for each thing that there is: how many of them are fine is seen before it is read. */
export const Meter = ({ of }: { of: ('ok' | 'warn' | 'none')[] }) => (
  <span aria-hidden="true" className="flex gap-[4px]">{of.map((s, i) => <span key={i} className="h-[4px] flex-1 rounded-[2px]" style={{ background: s === 'ok' ? 'var(--ok)' : s === 'warn' ? 'var(--warn)' : '#333' }} />)}</span>
);
/** The first letter of a site, for a list to have something to hold on to. The own one is empty. */
export const Tile = ({ name, own = false }: { name: string; own?: boolean }) => (
  <span aria-hidden="true" className={'flex-none w-[20px] h-[20px] rounded-[6px] grid place-items-center text-[11px] leading-none font-semibold uppercase ' + (name ? 'bg-surface-2 text-text-2' : own ? 'bg-ok' : 'border border-dashed border-[#626262]')}>{name.slice(0, 1)}</span>
);
/** How much it is, next to the others. `part`: from 0 to 1. */
export const Bar = ({ part, color }: { part: number; color: string }) => <span aria-hidden="true" className="block h-[6px] rounded-[3px] overflow-hidden"><span className="geo-line block h-full rounded-[3px]" style={{ background: color, transform: `translateX(${(part - 1) * 100}%)` }} /></span>;
