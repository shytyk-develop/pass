'use client';
import { useId } from 'react';
import { ENOUGH_COMPETITORS } from '@/lib/audit';
import { screen, useScreen } from '@/lib/geo-screen';
import { hostOf } from '@/lib/view/acts';
import type { GeoReport } from '@/lib/view/geo';
import { Fold, useShift } from '../../Fold';
import { Check, Chevron } from '../../icons';
import { Bar, INDENT, Meter, Source, Tile, TEXT_BUTTON, Title } from './parts';
import { Fit, Reveal } from './Reveal';

type Research = NonNullable<GeoReport['research']>;
/** All lines of the ranking: the drawing leads here. */
export const NAMED = 'named';
/** Before somebody asks for all of them. */
const FEW = 6;
type Kind = 'rival' | 'place';
type Line = { host: string; name: string; count: number; kinds: Kind[]; rival?: Research['competitors'][number]; places: Research['places_to_be_listed'] };
const COLOR = { rival: '#ededed', place: '#8a8a8a', other: '#4a4a4a' };

/** The same sites come up as competitors, as directories and in the answers. Here each of them is one line. */
function linesOf(r: Research, busy: boolean): Line[] {
  const all = new Map<string, Line>();
  const line = (host: string, name: string) => all.get(host) ?? all.set(host, { host, name, count: 0, kinds: [], places: [] }).get(host)!;
  for (const n of r.named) line(n.host, n.host).count = n.count;
  for (const c of r.competitors) Object.assign(line(hostOf(c.url), c.name), { name: c.name, rival: c }).kinds.push('rival');
  if (!busy) {
    for (const p of r.places_to_be_listed) {
      const l = line(hostOf(p.url), p.name);
      l.places.push(p);
      if (!l.kinds.includes('place')) l.kinds.push('place');
    }
  }
  return [...all.values()].sort((a, b) => b.count - a.count);
}

const GRID = 'grid items-center gap-x-[12px] grid-cols-[20px_minmax(0,112px)_minmax(0,1fr)_20px_14px] @min-[520px]/dock:grid-cols-[20px_minmax(0,184px)_minmax(0,1fr)_20px_14px]';

function Site({ l, r, most }: { l: Line; r: Research; most: number }) {
  const open = useScreen((s) => s.item === l.host);
  const body = useId();
  const asked = r.questions.flatMap((q, i) => (q.others.includes(l.host) ? [{ n: i + 1, text: q.text, key: q.key }] : []));
  return (
    <li data-item={l.host} className="geo-new">
      <button
        onClick={() => screen.toggleItem('competitors', l.host, open)} aria-expanded={open} aria-controls={body} aria-label={l.name + ', named in ' + l.count + ' of ' + r.answers + ' answers' + (l.kinds.includes('rival') ? ', competitor' : '') + (l.kinds.includes('place') ? ', you can be listed there' : '')}
        onPointerEnter={() => screen.heat(l.host)} onPointerLeave={() => screen.heat(null)}
        className={'geo-bar group w-[calc(100%+24px)] -mx-[12px] px-[12px] h-[40px] rounded-[8px] border-0 text-left text-[14px] leading-[20px] ' + GRID}
      >
        <Tile name={l.name} />
        <span className={'geo-row truncate ' + (open ? 'text-text' : 'text-text-2 group-hover:text-text')}>{l.name}</span>
        <Bar part={l.count / most} color={COLOR[l.kinds[0] ?? 'other']} />
        <span className="text-right text-[13px] text-muted tabular-nums">{l.count}</span>
        <Chevron size={14} className={'geo-turn text-subtle ' + (open ? 'rotate-90' : '')} />
      </button>
      <Fold id={body} open={open} lazy>
        <div className="pt-[8px] pb-[20px] pl-[32px] flex flex-col gap-[16px] text-[13px] leading-[20px] text-muted">
          {l.rival && (
            <ul className="m-0 p-0 list-none flex flex-col gap-[8px] max-w-[600px]">
              {l.rival.strengths.map((s, i) => <li key={i} className="flex gap-[10px]"><Check size={14} className="flex-none mt-[3px] text-subtle" /><span className="[overflow-wrap:anywhere] text-text-2">{s.text} <Source url={s.url}>source</Source></span></li>)}
              {!l.rival.strengths.length && <li>{l.rival.opened ? 'Nothing certain was found on its pages' : 'Its pages were not opened'}</li>}
            </ul>
          )}
          {l.places.map((p) => <p key={p.url} className="max-w-[600px] [overflow-wrap:anywhere]"><Source url={p.url}>{p.name}</Source><span className="block">{p.why}</span></p>)}
          {asked.length > 0 && (
            <span className="flex flex-wrap items-center gap-[6px]"><span className="mr-[6px] text-subtle">Named for question</span>
              {asked.map((q) => <button key={q.key} title={q.text} aria-label={'Question ' + q.n + ': ' + q.text} onClick={() => screen.show('questions', q.key, 'questions')} className="geo-pick min-w-[28px] h-[28px] px-[8px] rounded-[8px] border-0 text-[13px] tabular-nums">{q.n}</button>)}
            </span>
          )}
          {!l.places.length && <span><Source url={l.rival?.url ?? 'https://' + l.host}>{l.host}</Source></span>}
        </div>
      </Fold>
    </li>
  );
}

/** Who is named instead of the site, as a ranking, and in which words customers ask. */
export function Competitors({ r, busy }: { r: Research; busy: boolean }) {
  const kind = useScreen((s) => s.kind);
  const all = useScreen((s) => !!s.parts[NAMED]);
  const lines = linesOf(r, busy);
  const of = (k: Kind) => lines.filter((l) => l.kinds.includes(k)).length;
  const wanted = kind && of(kind) ? kind : null;
  const some = lines.filter((l) => !wanted || l.kinds.includes(wanted));
  const shown = all ? some : some.slice(0, FEW);
  const own = r.questions.reduce((n, q) => n + q.marks.filter((m) => m.state === 'named').length, 0);
  const most = Math.max(1, own, ...lines.map((l) => l.count));
  const list = useShift<HTMLUListElement>(shown.map((l) => l.host).join());
  const said = r.phrases.filter((p) => p.on_site).length;
  const filters: [Kind | null, string, number, string?][] = [[null, 'All', lines.length], ['rival', 'Competitors', of('rival'), COLOR.rival], ['place', 'Places to be listed', of('place'), COLOR.place]];
  return (
    <div className={INDENT} data-item={NAMED}>
      {!busy && (
        <div role="group" aria-label="Show" className="mb-[12px] flex flex-wrap gap-[8px]">
          {filters.filter(([k, , n]) => !k || n).map(([k, name, n, color]) => (
            <button key={name} onClick={() => screen.filter(k)} aria-pressed={wanted === k} className="geo-pick h-[32px] px-[12px] rounded-[8px] border-0 flex items-center gap-[8px] text-[13px] font-medium whitespace-nowrap">
              {color && <span aria-hidden="true" className="w-[8px] h-[8px] rounded-[2px]" style={{ background: color }} />}{name}<span className="font-normal text-subtle tabular-nums">{n}</span>
            </button>
          ))}
        </div>
      )}
      <div className={'h-[40px] text-[14px] leading-[20px] font-medium ' + GRID}>
        <Tile name="" own={own > 0} />
        <span className={own ? 'text-ok' : 'text-text'}>Your site</span>
        {own ? <Bar part={own / most} color="var(--ok)" /> : <span aria-hidden="true" className="block h-[2px]" style={{ background: 'radial-gradient(circle,#626262 1px,transparent 1.2px) 0 0/7px 2px' }} />}
        <span className={'text-right text-[13px] tabular-nums ' + (own ? 'text-ok' : 'text-text')}>{own}</span>
      </div>
      <Fit what={shown.length + (wanted ?? '')} className="-mx-[12px] px-[12px]">
        <ul ref={list} className="m-0 p-0 list-none">{shown.map((l) => <Site key={l.host} l={l} r={r} most={most} />)}</ul>
      </Fit>
      <div className="mt-[8px] flex flex-wrap items-center justify-between gap-x-[16px] gap-y-[4px] text-[13px] leading-[20px] text-subtle">
        <span>Named in how many of {r.answers} answers{!busy && r.competitors.length < ENOUGH_COMPETITORS && '. Few direct competitors came up'}</span>
        {some.length > FEW && <button onClick={() => screen.togglePart(NAMED, all)} aria-expanded={all} className={TEXT_BUTTON}>{all ? 'Show fewer' : 'Show all ' + some.length}</button>}
      </div>
      {!busy && r.phrases.length > 0 && (
        <section className="mt-[32px]">
          <Title right={said + ' of ' + r.phrases.length + ' on your site'}>Words customers use</Title>
          <Meter of={r.phrases.map((p) => (p.on_site ? 'ok' : 'none'))} />
          <ul className="m-0 mt-[16px] p-0 list-none flex flex-wrap gap-[8px]">
            {[...r.phrases].sort((a, b) => +a.on_site - +b.on_site).map((p) => (
              <li key={p.text} className={'min-h-[32px] px-[12px] py-[6px] rounded-[8px] flex items-center gap-[8px] text-[13px] leading-[20px] [overflow-wrap:anywhere] ' + (p.on_site ? 'bg-surface text-muted' : 'border border-dashed border-[#4a4a4a] !py-[5px] text-text')}>
                {p.on_site && <Check size={13} sw={2.4} className="flex-none text-ok" />}{p.text}<span className="sr-only">{p.on_site ? ', on your site' : ', not on your site'}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!busy && <Reveal className="mt-[24px]" pieces={[!!r.summary && { id: 'summary', name: 'Read the summary', body: r.summary }]} />}
    </div>
  );
}
