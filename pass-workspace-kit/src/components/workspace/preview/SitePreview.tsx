type PV = {
  url: string | null;
  liveUrl: string | null;
  draftOn: boolean;
  hasDraftChanges: boolean;
  caption: string;
  empty: boolean;
  host: string;
  hasSite: boolean;
};

export function SitePreview({ pv }: { pv: PV }) {
  const outline = pv.draftOn && pv.hasDraftChanges ? '2px dashed var(--accent-line)' : '2px solid transparent';
  return (
    <div
      className="ease rounded-[12px] overflow-hidden bg-surface min-h-[420px] relative"
      style={{ boxShadow: '0 0 0 1px var(--line), 0 30px 80px -30px rgba(0,0,0,0.9)', outline, outlineOffset: '-4px' }}
    >
      {pv.url ? (
        <iframe
          title={pv.draftOn ? 'Draft preview' : 'Live site'}
          src={pv.url}
          className="block w-full min-h-[420px] h-[540px] border-0 bg-white"
          sandbox="allow-scripts allow-same-origin allow-forms"
        />
      ) : (
        <div className="min-h-[420px] grid place-items-center px-[28px] text-center">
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
