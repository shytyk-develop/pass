import type { ApiGoogle } from '@/lib/engine/client';
import { day } from '@/lib/format';
import { Source, Tile } from './parts';

type Search = ApiGoogle['searches'][number];
/** So many of those above the site are named. */
const ABOVE = 4;

/** Never “not in Google”: only so many results were looked at. */
export const placeOf = (s: Search) => (s.state === 'failed' ? 'Not looked up' : s.place ? 'Place ' + s.place.position : s.looked ? 'Not among the first ' + s.looked : 'No results');
const color = (s: Search) => (s.place ? 'text-ok' : s.state === 'failed' ? 'text-warn' : 'text-text');

/** Where the site stands for one question, and who is above it. */
export function InGoogle({ s, when }: { s: Search; /** For whoever sees it apart from the others. */ when?: string }) {
  const others = s.place ? 'Above you' : 'Instead';
  const unknown = !!s.hidden && !s.place;
  return (
    <div className="flex flex-col gap-[8px] text-[13px] leading-[20px]">
      <p className="flex flex-wrap items-baseline gap-x-[8px]">
        <span className="text-subtle">Google</span>
        <span className={'font-medium ' + color(s)}>{s.place ? <Source url={s.place.url}>{placeOf(s)}</Source> : placeOf(s)}</span>
        {s.query && <span className="text-subtle [overflow-wrap:anywhere]">for “{s.query}”{when && ' · ' + when}</span>}
      </p>
      {s.why && <p className="text-muted [overflow-wrap:anywhere]">{s.why}</p>}
      {s.above.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-[16px] gap-y-[8px] text-text-2">
          <span className="text-subtle">{others}</span>
          {s.above.slice(0, ABOVE).map((host) => <span key={host} className="min-w-0 flex items-center gap-[8px]"><Tile name={host} /><span className="min-w-0 [overflow-wrap:anywhere]">{host}</span></span>)}
          {s.above.length > ABOVE && <span className="text-subtle">+{s.above.length - ABOVE}</span>}
        </p>
      )}
      {(s.approximate || unknown) && (
        <p className="text-subtle">{[s.approximate && 'Approximate: Olostep couldn’t search from your customers’ country', unknown && s.hidden + (s.hidden === 1 ? ' result' : ' results') + ' had no address, so your site may be among them'].filter(Boolean).join('. ')}</p>
      )}
    </div>
  );
}

/** All that Google was asked, for when there is no picture of the questions to put it in. */
export function Places({ google, now }: { google: ApiGoogle; now: number }) {
  const { credits } = google;
  return (
    <>
      <ul className="m-0 p-0 list-none flex flex-col gap-[20px]">
        {google.searches.map((s) => <li key={s.text} className="geo-in flex flex-col gap-[4px]">{s.by_name && <span className="text-[13px] leading-[20px] text-subtle">Found by name</span>}<p className="text-[14px] leading-[20px] text-text [overflow-wrap:anywhere]">{s.text}</p><InGoogle s={s} /></li>)}
      </ul>
      <p className="mt-[16px] text-[13px] leading-[20px] text-subtle">
        {day(Date.parse(google.made_at), now)}, for the whole country and not for one town. {credits.known || !credits.unknown ? 'Olostep took ' + credits.known + (credits.known === 1 ? ' credit' : ' credits') : 'Olostep hasn’t said what it took'}
      </p>
    </>
  );
}
