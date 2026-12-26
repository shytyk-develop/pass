import type { ReactNode } from 'react';
import { reportUrl } from '@/lib/engine/client';
import { Out, QUIET } from '../WindowParts';
import { short } from '@/lib/view/geo';

/** Nobody can promise more than this. */
export const HONEST = 'Nobody can guarantee a place in AI answers. This shows what is missing';
/** The same distance from the edges as in the head and the foot. */
export const SIDE = 'px-[12px] @min-[540px]/dock:px-[20px]';
export const FIELD = 'w-full h-[40px] px-[12px] rounded-[10px] border border-line bg-bg text-text text-[14px] outline-none focus:border-accent-line';

export const Head = ({ children }: { children: ReactNode }) => <h3 className="text-[13px] leading-[20px] font-medium text-text">{children}</h3>;

export const Said = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="max-w-[640px]">
    <dt className="text-subtle">{k}</dt>
    <dd className="m-0 text-text-2 [overflow-wrap:anywhere]">{children}</dd>
  </div>
);

/** An address that a stranger's page or an agent has given: only http leads anywhere, and it says where to. */
export const Source = ({ url, children }: { url: string; children?: ReactNode }) => (/^https?:\/\//.test(url) ? <Out href={url} whole>{children ?? short(url)}</Out> : <>{children ?? url}</>);

/** The report for other tools and people. */
export const Files = ({ site }: { site: string }) => (
  <div className="flex flex-wrap items-center gap-[8px]">
    <span className="text-[13px] leading-[20px] text-muted">The whole report</span>
    <a href={reportUrl(site, 'md')} download className={QUIET + ' !h-[28px] !px-[10px]'}>Markdown</a>
    <a href={reportUrl(site, 'json')} download className={QUIET + ' !h-[28px] !px-[10px]'}>JSON</a>
  </div>
);
