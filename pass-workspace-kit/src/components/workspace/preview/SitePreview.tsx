import { useState } from 'react';

/** A page in the preview. `slot`: which place of which site it is; another `key` in the same slot is loaded anew. */
type Page = { slot: string; key: string; url: string };

type PV = {
  page: Page | null;
  next: (Page & { site: string }) | null;
  draftOn: boolean;
  hasDraftChanges: boolean;
  host: string;
  hasSite: boolean;
};

/** Pages that stay loaded, the one on screen included. */
const MAX_PAGES = 5;

/**
 * The pages opened last stay loaded out of sight, so going back to a site shows it at once and where it was scrolled to.
 * They keep the order in which they came: a frame that moves in the document would load again.
 */
function usePages({ page, next }: PV) {
  const [pages, setPages] = useState<Page[]>([]);
  const [recent, setRecent] = useState<string[]>([]); // slots, the last one first
  const put = (p: Page, order: string[]) => {
    const keep = order.slice(0, MAX_PAGES);
    setRecent(keep);
    setPages((pages.some((x) => x.slot === p.slot) ? pages.map((x) => (x.slot === p.slot ? p : x)) : [...pages, p]).filter((x) => keep.includes(x.slot)));
  };
  if (page && (recent[0] !== page.slot || !pages.some((x) => x.key === page.key))) put(page, [page.slot, ...recent.filter((x) => x !== page.slot)]);
  else if (next && !recent.some((x) => x.startsWith(next.site + ':'))) {
    put({ slot: next.slot, key: next.key, url: next.url }, [...recent.slice(0, 1), next.slot, ...recent.slice(1)]);
  }
  return pages;
}

export function SitePreview({ pv }: { pv: PV }) {
  const pages = usePages(pv);
  const outline = pv.draftOn && pv.hasDraftChanges ? '2px dashed var(--accent-line)' : '2px solid transparent';
  return (
    <div
      className="ease h-full rounded-[12px] overflow-hidden bg-surface relative"
      style={{ boxShadow: '0 0 0 1px var(--line), 0 30px 80px -30px rgba(0,0,0,0.9)', outline, outlineOffset: '-4px' }}
    >
      {pages.map((p) => {
        const on = p.slot === pv.page?.slot;
        return (
          <div key={p.key} className="page absolute inset-0" data-on={on} inert={!on}>
            <iframe
              title={p.slot.endsWith(':draft') ? 'Draft preview' : 'Live site'}
              src={p.url}
              className="block w-full h-full border-0 bg-white"
              sandbox="allow-scripts allow-same-origin allow-forms"
            />
          </div>
        );
      })}
      {!pv.page && (
        <div className="h-full grid place-items-center px-[28px] text-center">
          <div>
            <p className="text-[15px] text-text-2">{!pv.hasSite ? 'Your site will be here' : pv.draftOn ? 'No preview yet' : 'This site has no address yet'}</p>
            <p className="mt-[6px] text-[13px] text-muted max-w-[22rem]">
              {!pv.hasSite ? 'Connect a repository, and Pass will show the live site and its drafts.'
                : pv.draftOn ? 'When a draft is ready, Pass will load it here. Live stays on ' + pv.host + ' until you approve.'
                  : 'Open Add site, choose ' + pv.host + ' and enter the address visitors use.'}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
