'use client';
import type { KeyboardEvent } from 'react';
import { auditing } from '@/lib/audit';
import type { ApiGeo, ApiGoogle } from '@/lib/engine/client';
import { day, plural } from '@/lib/format';
import { screen, useScreen } from '@/lib/geo-screen';
import { useWorkspace } from '@/lib/store';
import { hostOf } from '@/lib/view/acts';
import type { GeoReport, Question } from '@/lib/view/geo';
import { ArrowLeft, ArrowRight, Check, Close, Spinner, Warn } from '../../icons';
import { Editor } from './Editor';
import { InGoogle, placeOf, Places } from './Google';
import { Names } from './Names';
import { OlostepKey } from './Olostep';
import { Host, INDENT, List, Said, Tile, TEXT_BUTTON } from './parts';
import { Fit, Reveal } from './Reveal';

type Research = NonNullable<GeoReport['research']>;

/** Sites in the picture besides the own one, at most. All of them are in the row with the competitors. */
const LINES = 6;
const BY_NAME = { found: 'Found', not_found: 'Not found', other: 'Something else' };
const SITE = { yes: 'Your pages answer it', partly: 'Your pages answer a part of it', no: 'Your pages don’t answer it' };
const ROUND = 'ease w-[32px] h-[32px] grid place-items-center rounded-[8px] border-0 bg-surface-2 text-text-2 hover:text-white disabled:opacity-35';

/** How often a site is named for a question, of all sources that were asked: the more, the larger. */
function Dot({ part, own }: { part: number; own: boolean }) {
  return (
    <span className="grid place-items-center h-[32px]">
      <span className="geo-dot block w-[10px] h-[10px] rounded-full" style={{ background: !part ? '#3a3a3a' : own ? 'var(--ok)' : '#c7c7c7', transform: `scale(${part ? 0.55 + 0.45 * part : 0.3})` }} />
    </span>
  );
}

/** Every question is a column and every site a line. A dot: there the answers name it. */
function Map({ r, at, busy }: { r: Research; at: number; busy: boolean }) {
  const sites = r.named.slice(0, LINES);
  const n = r.questions.length;
  const move = (e: KeyboardEvent) => {
    const by = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    const to = by && (e.currentTarget.children[at + by] as HTMLElement | undefined);
    if (to && r.questions[at + by]) { e.preventDefault(); to.focus(); screen.pick('questions', r.questions[at + by].key); }
  };
  const share = (q: Question, host: string | null) => q.answers.filter((a, i) => q.marks[i].state !== 'wait' && q.marks[i].state !== 'busy' && (host ? a.urls.some((u) => hostOf(u) === host) : a.status === 'named')).length / Math.max(1, q.answers.length);
  const line = (host: string | null, row: number) => (
    <div key={host ?? ''} className="col-span-full grid grid-cols-subgrid items-center pointer-events-none" style={{ gridRow: row }} aria-hidden="true">
      <span className={'truncate pr-[12px] text-[13px] leading-[20px] ' + (host ? 'text-text-2' : r.site_in_results ? 'text-ok font-medium' : 'text-text font-medium')}>{host ?? 'Your site'}</span>
      {r.questions.map((q) => <Dot key={q.key} part={share(q, host)} own={!host} />)}
    </div>
  );
  return (
    <div className="grid" style={{ gridTemplateColumns: `clamp(92px,24cqw,168px) repeat(${n},minmax(0,1fr))`, gridTemplateRows: `32px repeat(${sites.length + 1},32px) 6px` }}>
      {/* The columns lie under the dots, so that each can be pressed over its whole height. */}
      <div role="group" aria-label="Questions" onKeyDown={busy ? undefined : move} className="grid grid-cols-subgrid col-span-full row-span-full">
        {r.questions.map((q, i) => (
          <button
            key={q.key} style={{ gridColumn: i + 2 }} tabIndex={i === at ? 0 : -1} aria-pressed={i === at} disabled={busy} aria-label={'Question ' + (i + 1) + ': ' + q.text + '. ' + (q.seen ? q.said + (q.others.length ? '. Named: ' + q.others.join(', ') : '') : 'Not asked yet')} title={q.text}
            onClick={() => screen.pick('questions', q.key)} onPointerEnter={() => { if (!busy) screen.heat(q.key); }} onPointerLeave={() => screen.heat(null)}
            className="geo-column flex justify-center pt-[6px] mx-[2px] p-0 rounded-[8px] border-0 text-[12px] leading-[20px] tabular-nums"
          >{i + 1}</button>
        ))}
      </div>
      {line(null, 2)}
      {sites.map((s, i) => line(s.host, i + 3))}
    </div>
  );
}

/** The one question that is looked at. */
function Shown({ r, at, busy, when }: { r: Research; at: number; busy: boolean; /** Google was asked then. */ when: string }) {
  const q = r.questions[at];
  const go = (by: number) => screen.pick('questions', r.questions[at + by].key);
  const near = q.who_answers.some((w) => w.local !== false);
  return (
    <div className="mt-[12px] p-[20px] rounded-[12px] bg-surface">
      <div className="flex items-start gap-[16px]">
        <Fit what={q.key} className="flex-1 min-w-0"><p key={q.key} className="geo-in text-[18px] leading-[26px] font-medium text-text text-balance [overflow-wrap:anywhere]">{q.text}</p></Fit>
        {!busy && (
          <span className="flex-none flex items-center gap-[4px]">
            <button onClick={() => go(-1)} disabled={at === 0} aria-label="Previous question" className={ROUND}><ArrowLeft size={16} /></button>
            <button onClick={() => go(1)} disabled={at === r.questions.length - 1} aria-label="Next question" className={ROUND}><ArrowRight size={16} /></button>
          </span>
        )}
      </div>
      <Fit what={q.key + q.seen} className="mt-[16px]">
        <div className="flex flex-wrap items-center gap-x-[20px] gap-y-[10px] text-[13px] leading-[20px]">
          {q.seen && !q.now ? (
            <>
              <span className={'flex items-center gap-[8px] font-medium ' + (q.own ? 'text-ok' : 'text-text')}>{q.own ? <Check size={14} sw={2.4} /> : <Close size={14} />}{q.own ? 'You are named' : 'You are not named'}</span>
              {q.others.slice(0, 4).map((host) => <span key={host} className="geo-in flex items-center gap-[8px] text-text-2"><Tile name={host} />{host}</span>)}
              {q.others.length > 4 && <span className="text-subtle">+{q.others.length - 4}</span>}
              {!q.others.length && !q.other_wish && <span className="text-subtle">Nobody else is either</span>}
            </>
          ) : <span className="flex items-center gap-[8px] text-muted"><Spinner size={13} />{q.now ? 'Asking' : 'Waits for its turn'}</span>}
        </div>
      </Fit>
      {q.other_wish && q.seen && <p className="geo-in mt-[12px] flex gap-[8px] text-[13px] leading-[20px] text-warn"><Warn size={14} className="flex-none mt-[3px]" />People who search this want something else</p>}
      {q.google && q.seen && !q.now && <div className="mt-[16px] pt-[16px] border-t border-line-soft"><InGoogle s={q.google} when={when} /></div>}
      {!busy && (
        <Reveal
          className="mt-[20px]" about={q.key}
          pieces={[
            { id: 'missing', name: 'What’s missing', body: <>{SITE[q.site_answers]}{q.missing && <span className="block mt-[6px] text-text">{q.missing}</span>}</> },
            q.who_answers.length > 0 && {
              id: 'why', name: 'Why they are named', body: (
                <ul className="m-0 p-0 list-none flex flex-col gap-[12px]">
                  {!near && <li className="text-muted">No local answer was found, so these are from elsewhere</li>}
                  {q.who_answers.map((w) => <li key={w.url}><Host url={w.url} /><span className="block text-[13px] leading-[20px] text-muted">{w.why}{!w.in_results && <span className="text-subtle"> · not in the search results</span>}</span></li>)}
                </ul>
              ),
            },
            { id: 'asked', name: 'How it was asked', body: <ul className="m-0 p-0 list-none flex flex-col gap-[4px]">{q.searches.map((s) => <li key={s}>{s}</li>)}</ul> },
          ]}
        />
      )}
    </div>
  );
}

/** What customers ask, who comes up, and whether the site does. */
export function Questions({ r, report, geo, change }: { r: Research | null; report: GeoReport; geo: ApiGeo; /** Ask for other customers. */ change: () => void }) {
  const { google, busy } = report;
  const { olostep, questions } = geo;
  const site = useWorkspace((s) => s.siteId) ?? '';
  const named = google?.searches.find((s) => s.by_name), others = google?.searches.filter((s) => !s.by_name) ?? [];
  const heard = report.answers?.byName;
  const said = r && !r.byName ? r.found_by_name : null, known = r?.byName ?? (said ? null : named);
  const piece = useScreen((s) => s.piece);
  const needsKey = 'See where your site stands in Google itself, and who is above it. This needs a key of Olostep.';
  return (
    <div className={INDENT}>
      {r ? <Asked r={r} busy={busy} now={report.now} google={google} /> : google ? <Places google={google} now={report.now} /> : <p className="text-[13px] leading-[20px] text-muted">There is no search to show yet</p>}
      {!busy && report.credits && (report.credits.known > 0 || report.credits.unknown > 0) && !google && <p className="mt-[12px] text-[13px] leading-[20px] text-subtle">For Google, Olostep took {plural(report.credits.known, 'credit')} of at most {report.credits.limit}{report.credits.unknown > 0 && ', and has not said all'}</p>}
      {!busy && (
        <Reveal
          className="mt-[20px]" held={[piece, screen.choose]}
          pieces={[
            !!(r?.found_by_name || named || heard) && {
              id: 'name', name: 'Found by name', hint: known ? (known.place || !known.looked ? placeOf(known) : 'Not in the first ' + known.looked) : said ? BY_NAME[said.status] : undefined, body: (
                <div className="flex flex-col gap-[12px]">
                  <p className="text-muted">Whether the site is known. It isn’t counted with the questions</p>
                  {said && <p>{said.note}{said.url && <> <Host url={said.url} /></>}</p>}
                  {named && <InGoogle s={named} />}
                  {heard && <p>AI assistants: {heard[0].toLowerCase() + heard.slice(1)}</p>}
                </div>
              ),
            },
            r && google && { id: 'google', name: 'Google', hint: others.filter((s) => s.place).length + ' of ' + others.length, body: <Places google={google} now={report.now} /> },
            !olostep.ready && { id: 'key', name: google ? 'Olostep' : 'Google', hint: olostep.problem ? 'The key doesn’t work' : 'Needs a key', body: <OlostepKey olostep={olostep}>{needsKey}</OlostepKey> },
            olostep.ready && !google && { id: 'google', name: 'Google', hint: 'Not asked yet', body: 'The next full audit asks Google where your site stands for each question, and who is above it. Press “Check again” above' },
            (olostep.ready || questions.length > 0) && geo.customers.known && { id: 'edit', name: 'Edit questions', hint: questions.length, body: (
              <div className="flex flex-col gap-[28px]">
                {geo.names && <Names key={'names ' + site} site={site} {...geo.names} />}
                <Editor key={site} site={site} questions={questions} hold={auditing(geo) ? 'Wait until the audit is done' : ''} />
              </div>
            ) },
            r && {
              id: 'about', name: 'About this search', hint: r.searches, body: (
                <List>
                  <Said k="Customers">{r.who} <button onClick={change} className={TEXT_BUTTON + ' ml-[6px]'}>Change</button></Said>
                  <Said k="Made by">{r.names.join(', ')}<span className="text-muted">, {r.searches} {r.searches === 1 ? 'search' : 'searches'}, {r.pages} {r.pages === 1 ? 'page' : 'pages'} opened</span></Said>
                  <Said k="Good to know"><span className="text-muted">{r.note && r.note.replace(/\.?$/, '. ')}{r.sources.includes('google') ? 'In one town Google can show something else' : 'Google’s local results can differ'}, and nobody can guarantee a place in AI answers</span></Said>
                </List>
              ),
            },
          ]}
        />
      )}
    </div>
  );
}

/** The picture of all questions, and the one that is looked at. */
function Asked({ r, busy, now: today, google }: { r: Research; busy: boolean; now: number; google: ApiGoogle | null }) {
  const item = useScreen((s) => s.item);
  const now = r.questions.findIndex((q) => q.now), chosen = r.questions.findIndex((q) => q.key === item);
  const told = r.questions.findLastIndex((q) => q.seen);
  const at = busy ? Math.max(0, now >= 0 ? now : told) : Math.max(0, chosen);
  return r.questions.length > 0 ? <><Map r={r} at={at} busy={busy} /><Shown r={r} at={at} busy={busy} when={google ? day(Date.parse(google.made_at), today) : ''} /></> : <p className="text-[13px] leading-[20px] text-muted">No question was searched for, so nothing can be said here</p>;
}
