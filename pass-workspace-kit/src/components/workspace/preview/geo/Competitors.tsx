'use client';
import { ENOUGH_COMPETITORS } from '@/lib/audit';
import { screen } from '@/lib/geo-screen';
import { hostOf } from '@/lib/view/acts';
import type { GeoReport } from '@/lib/view/geo';
import { Check } from '../../icons';
import { placeOf } from './Google';
import { INDENT, Meter, Source, Title } from './parts';
import { Asked, Ranking, type Site } from './Ranking';
import { Reveal } from './Reveal';

type Research = NonNullable<GeoReport['research']>;
/** All lines of the ranking: the drawing leads here. */
export const NAMED = 'named';
type Line = Site & { rival?: Research['competitors'][number]; places: Research['places_to_be_listed'] };

/** The same sites come up as competitors, as directories and in the answers. Here each of them is one line. */
function linesOf(r: Research, busy: boolean): Line[] {
  const all = new Map<string, Line>();
  const line = (host: string, name: string) => all.get(host) ?? all.set(host, { id: host, name, count: 0, kinds: [], places: [] }).get(host)!;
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

/** What is known of one of them: why it is named, where one can be listed, and for which questions it came up. */
function Inside({ l, r }: { l: Line; r: Research }) {
  return (
    <>
      {l.rival && (
        <ul className="m-0 p-0 list-none flex flex-col gap-[8px] max-w-[600px]">
          {l.rival.strengths.map((s, i) => <li key={i} className="flex gap-[10px]"><Check size={14} className="flex-none mt-[3px] text-subtle" /><span className="[overflow-wrap:anywhere] text-text-2">{s.text} <Source url={s.url}>source</Source></span></li>)}
          {!l.rival.strengths.length && <li>{l.rival.opened ? 'Nothing certain was found on its pages' : 'Its pages were not opened'}</li>}
        </ul>
      )}
      {l.places.map((p) => <p key={p.url} className="max-w-[600px] [overflow-wrap:anywhere]"><Source url={p.url}>{p.name}</Source><span className="block">{p.why}</span>{p.how
        ? <span className="block text-text-2">{p.how.what.replace(/\.$/, '')} <Source url={p.how.url}>source</Source></span>
        : <span className="block text-subtle">Not checked whether you can be listed there</span>}</p>)}
      <Asked of={r.questions.flatMap((q, i) => (q.others.includes(l.id) ? [{ key: q.key, n: i + 1, text: q.text, go: () => screen.show('questions', q.key, 'questions') }] : []))}>Named for question</Asked>
      {!l.places.length && <span><Source url={l.rival?.url ?? 'https://' + l.id}>{l.id}</Source></span>}
    </>
  );
}

/** Who is named instead of the site, as a ranking, and in which words customers ask. */
export function Competitors({ r, busy }: { r: Research; busy: boolean }) {
  const lines = linesOf(r, busy);
  const own = r.questions.reduce((n, q) => n + q.marks.filter((m) => m.state === 'named').length, 0);
  const said = r.phrases.filter((p) => p.on_site).length;
  return (
    <div className={INDENT} data-item={NAMED}>
      <Ranking
        id={NAMED} row="competitors" sites={lines} own={own} filters={!busy} heats said={(n) => 'named in ' + n + ' of ' + r.answers + ' answers'} inside={(l) => <Inside l={l} r={r} />}
        note={<>Named in how many of {r.answers} answers{!busy && r.competitors.length < ENOUGH_COMPETITORS && '. Few direct competitors came up'}</>}
      />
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
      {!busy && <Reveal className="mt-[24px]" pieces={[!!r.summary && { id: 'summary', name: 'Read the summary', body: <>{r.summary}{r.byName && <span className="block mt-[6px] text-muted">By its name in Google: {placeOf(r.byName)}</span>}</> }]} />}
    </div>
  );
}
