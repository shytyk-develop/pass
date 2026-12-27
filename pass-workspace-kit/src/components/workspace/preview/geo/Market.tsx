'use client';
import { useId, useState, type ReactNode } from 'react';
import { ENOUGH_COMPETITORS } from '@/lib/audit';
import type { GeoReport } from '@/lib/view/geo';
import { Fold } from '../../Grow';
import { Chevron } from '../../icons';
import { Reveal } from '../WindowParts';
import { Files, Head, HONEST, Said, SIDE, Source } from './parts';

type Research = NonNullable<GeoReport['research']>;
type Question = Research['questions'][number];

const NAMED = { found: 'By its name, the site is found', not_found: 'By its name, the site is not found', other: 'By its name, something else is found' };
const TEXT = 'max-w-[720px] text-[13px] leading-[20px] text-muted [overflow-wrap:anywhere]';

const End = ({ site }: { site: string }) => (
  <div className={SIDE + ' py-[20px] flex flex-col gap-[16px] text-[13px] leading-[20px] text-subtle'}>
    <Files site={site} />
    <p className="max-w-[720px]">The searches were made by Claude’s own web search. These are not the local results of Google. {HONEST}</p>
  </div>
);

/** Who is named instead of the site, and where it says so. */
export function Competitors({ r, site }: { r: Research; site: string }) {
  return (
    <>
      <div className={SIDE + ' py-[16px] border-b border-line-soft flex flex-col gap-[8px]'}>
        {r.summary && <p className={TEXT + ' !text-[14px] !text-text-2'}>{r.summary}</p>}
        {r.found_by_name && <p className={TEXT}>{NAMED[r.found_by_name.status]}: {r.found_by_name.note}{r.found_by_name.url && <> · <Source url={r.found_by_name.url} /></>}</p>}
        <p className={TEXT + ' !text-subtle'}>Customers: {r.who}</p>
      </div>
      {r.competitors.length < ENOUGH_COMPETITORS && (
        <div className={SIDE + ' py-[16px] border-b border-line-soft'}>
          <p className={TEXT}>{r.competitors.length ? <>The search found few direct competitors: {r.competitors.length}. So this comparison says little about the market</> : 'The search found no direct competitor for certain'}</p>
        </div>
      )}
      <ul className="m-0 p-0 list-none">
        {r.competitors.map((c, i) => (
          <li key={c.url}>
            <Reveal i={i}>
              <div className={SIDE + ' py-[14px] border-b border-line-soft'}>
                <h3 className="text-[14px] leading-[20px] font-medium [overflow-wrap:anywhere]">{c.name}</h3>
                <p className="text-[13px] leading-[20px] text-muted"><Source url={c.url} /></p>
                {c.strengths.length > 0 ? (
                  <ul className="m-0 mt-[8px] p-0 list-none flex flex-col gap-[6px] text-[13px] leading-[20px]">
                    {c.strengths.map((s, j) => <li key={j} className="max-w-[720px] [overflow-wrap:anywhere]"><span className="text-text-2">{s.text}</span> <span className="block text-muted"><Source url={s.url} /></span></li>)}
                  </ul>
                ) : <p className="mt-[8px] text-[13px] leading-[20px] text-subtle">{c.opened ? 'Nothing certain was found on its pages' : 'Its pages were not opened, so nothing is said about them'}</p>}
              </div>
            </Reveal>
          </li>
        ))}
      </ul>
      {(r.places_to_be_listed.length > 0 || r.phrases.length > 0) && (
        <div className={SIDE + ' pt-[20px] flex flex-col gap-[24px] text-[13px] leading-[20px] text-muted'}>
          {r.places_to_be_listed.length > 0 && (
            <section>
              <Head>Where such sites are listed</Head>
              <ul className="m-0 mt-[4px] p-0 list-none flex flex-col gap-[6px]">
                {r.places_to_be_listed.map((p) => <li key={p.url} className="max-w-[720px] [overflow-wrap:anywhere]"><Source url={p.url}>{p.name}</Source> · {p.why}</li>)}
              </ul>
            </section>
          )}
          {r.phrases.length > 0 && (
            <section>
              <Head>Words that customers use</Head>
              <ul className="m-0 mt-[8px] p-0 list-none flex flex-wrap gap-[6px]">
                {r.phrases.map((p) => <li key={p.text} className="px-[8px] py-[2px] rounded-[6px] border border-line-soft text-text-2 [overflow-wrap:anywhere]">{p.text}{!p.on_site && <span className="text-subtle"> · not on the site</span>}</li>)}
              </ul>
            </section>
          )}
        </div>
      )}
      <End site={site} />
    </>
  );
}

const SITE = { yes: 'The site answers it', partly: 'The site answers a part', no: 'The site doesn’t answer it' };

/** What customers ask, who comes up, and whether the site does. Every one of these was searched for. */
export function Questions({ r, site }: { r: Research; site: string }) {
  const all = r.questions.length;
  return (
    <>
      <div className={SIDE + ' py-[16px] border-b border-line-soft'}>
        <p className={TEXT + ' !text-[14px] !text-text-2'}>{all ? <>The site came up for {r.site_in_results} of {all} {all === 1 ? 'question' : 'questions'} that were searched for</> : 'No question was searched for, so nothing can be said here'}</p>
        <p className={TEXT + ' !text-subtle'}>Customers: {r.who}</p>
      </div>
      <ul className="m-0 p-0 list-none">{r.questions.map((q, i) => <li key={i}><Reveal i={i}><Row q={q} /></Reveal></li>)}</ul>
      <End site={site} />
    </>
  );
}

const Mark = ({ on, children }: { on: boolean; children: ReactNode }) => (on ? <span className="flex-none px-[6px] rounded-[5px] border border-line text-[12px] leading-[18px] text-text-2 whitespace-nowrap">{children}</span> : null);

function Row({ q }: { q: Question }) {
  const [open, setOpen] = useState(false);
  const body = useId();
  return (
    <div className="border-b border-line-soft">
      <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={body} className={'group w-full border-0 bg-transparent text-left flex items-start ' + SIDE}>
        <span className="min-w-0 flex-1 py-[10px]">
          <span className="block text-[14px] leading-[20px] text-text [overflow-wrap:anywhere]">{q.text}</span>
          <span className="block text-[13px] leading-[20px] text-muted">
            <span className={q.site_in_results ? 'text-ok' : 'text-warn'}>{q.site_in_results ? 'In the results' : 'Not in the results'}</span> · {SITE[q.site_answers]}
          </span>
        </span>
        <Chevron size={14} className={'flex-none mt-[14px] ml-[8px] text-subtle transition-transform duration-300 group-hover:text-text motion-reduce:transition-none ' + (open ? 'rotate-90' : '')} />
      </button>
      <div id={body}>
        <Fold open={open}>
          <dl className={'m-0 pb-[16px] flex flex-col gap-[12px] text-[13px] leading-[20px] ' + SIDE}>
            {q.missing && <Said k="Missing on the site">{q.missing}</Said>}
            <Said k="Searched for">{q.searches.map((s) => '“' + s + '”').join(', ')}</Said>
            <Said k="Who answers it">
              {!q.who_answers.some((w) => w.local !== false) && <p className="mb-[8px]">No local answer was found{q.who_answers.length > 0 && '. These pages are from elsewhere'}</p>}
              <ul className="m-0 p-0 list-none flex flex-col gap-[8px]">
                {q.who_answers.map((w) => (
                  <li key={w.url} className="[overflow-wrap:anywhere]">
                    <span className="flex flex-wrap items-center gap-x-[8px] gap-y-[2px]"><span className="min-w-0"><Source url={w.url} /></span><Mark on={w.in_results}>In the results</Mark><Mark on={w.opened}>Page opened</Mark></span>
                    <span className="block text-muted">{w.why}</span>
                  </li>
                ))}
              </ul>
            </Said>
          </dl>
        </Fold>
      </div>
    </div>
  );
}
