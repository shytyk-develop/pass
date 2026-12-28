'use client';
import { useState, type ReactNode } from 'react';
import { screen } from '@/lib/geo-screen';
import { ui } from '@/lib/store';
import type { GeoReport, GeoRow } from '@/lib/view/geo';
import { Fold } from '../../Fold';
import { Bang, Check, Chevron, Close, Coin, People, Person, Pin, Tag } from '../../icons';
import { Findings } from './Findings';
import { Bar, INDENT, List, Meter, Note, Said, Source, TEXT_BUTTON, Title } from './parts';
import { Reveal } from './Reveal';

/** So many pages are on screen while the site is read. The newest is the last one. */
const PAGES = 8;
/** Parts of the site by name, at most. */
const PARTS = 5;
const MONO = 'm-0 p-0 list-none flex flex-col gap-[4px] mono text-[12px] leading-[20px] text-muted [overflow-wrap:anywhere]';
const ICON: Record<string, ReactNode> = { who: <Person size={16} />, what: <Tag size={16} />, for_whom: <People size={16} />, where: <Pin size={16} />, price: <Coin size={16} /> };

/** One thing that AI should learn from the site. A long one is cut, and opens when it is pressed. */
function Fact({ name, icon, text }: { name: string; icon: ReactNode; text: string | null }) {
  const [open, setOpen] = useState(false);
  const long = (text?.length ?? 0) > 70;
  return (
    <button
      onClick={() => setOpen(!open)} disabled={!long} aria-expanded={long ? open : undefined}
      className={'min-h-[88px] @min-[440px]/dock:min-h-[112px] p-[16px] rounded-[12px] text-left flex flex-col items-start justify-between gap-[16px] ' + (text ? 'geo-card border-0' : 'bg-transparent border border-dashed border-[#6b4c17]')}
    >
      <span className={'flex items-center gap-[8px] text-[13px] leading-[20px] ' + (text ? 'text-subtle' : 'text-warn')}>{icon}{name}</span>
      <span className={'text-[14px] leading-[20px] [overflow-wrap:anywhere] ' + (text ? 'text-text ' : 'text-muted ') + (open ? '' : 'line-clamp-2')}>{text ?? 'Your site doesn’t say'}</span>
    </button>
  );
}

type Page = GeoReport['pages'][number];
/** The parts of a site by the first word of the address: “/blog”, and “/nl/blog” where a language comes first. */
function partsOf(pages: Page[]): { name: string; pages: Page[] }[] {
  const all = new Map<string, Page[]>();
  for (const page of pages) {
    const words = page.text.split('?')[0].split('/').slice(1).filter(Boolean);
    const name = words.slice(0, /^[a-z]{2}(-[a-z]{2})?$/i.test(words[0] ?? '') ? 2 : 1).map((w) => '/' + w).join('');
    all.set(name, [...(all.get(name) ?? []), page]);
  }
  // A page without others below it is no part of its own.
  const parts = [...all].filter(([name, of]) => name && of.length > 1).map(([name, of]) => ({ name, pages: of })).sort((a, b) => b.pages.length - a.pages.length);
  const shown = parts.slice(0, PARTS), rest = parts.slice(PARTS).flatMap((x) => x.pages), kept = new Set(parts.flatMap((x) => x.pages));
  const single = pages.filter((x) => !kept.has(x));
  return [...(single.length ? [{ name: parts.length ? 'Main pages' : 'All pages', pages: single }] : []), ...shown, ...(rest.length ? [{ name: 'Other sections', pages: rest }] : [])];
}

/** What of the site was read: its parts, with as many pages as they have. The addresses are behind them. */
function Sections({ pages, first }: { pages: Page[]; /** Nothing is above it. */ first: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const parts = partsOf(pages), most = Math.max(...parts.map((x) => x.pages.length));
  return (
    <section className={first ? '' : 'mt-[32px]'}>
      <Title right={pages.length + (pages.length === 1 ? ' page' : ' pages')}>What was read</Title>
      <ul className="m-0 p-0 list-none">
        {parts.map((x) => (
          <li key={x.name}>
            <button
              onClick={() => setOpen(open === x.name ? null : x.name)} aria-expanded={open === x.name} aria-label={x.name + ', ' + x.pages.length + (x.pages.length === 1 ? ' page' : ' pages')}
              className="geo-bar group w-[calc(100%+24px)] -mx-[12px] px-[12px] h-[40px] rounded-[8px] border-0 text-left text-[14px] leading-[20px] grid items-center gap-x-[12px] grid-cols-[minmax(0,144px)_minmax(0,1fr)_24px_14px] @min-[520px]/dock:grid-cols-[minmax(0,216px)_minmax(0,1fr)_24px_14px]"
            >
              <span className={'geo-row truncate ' + (open === x.name ? 'text-text' : 'text-text-2 group-hover:text-text')}>{x.name}</span>
              <Bar part={x.pages.length / most} color="#8a8a8a" />
              <span className="text-right text-[13px] text-muted tabular-nums">{x.pages.length}</span>
              <Chevron size={14} className={'geo-turn text-subtle ' + (open === x.name ? 'rotate-90' : '')} />
            </button>
            <Fold open={open === x.name} lazy><ul className={MONO + ' pt-[4px] pb-[16px]'}>{x.pages.map((a) => <li key={a.id}>{a.text}</li>)}</ul></Fold>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** While the site is read, its pages. Then what it says about itself. */
export function SiteFacts({ report }: { report: GeoReport }) {
  const { review, busy, pages } = report;
  if (busy) {
    const last = report.active === 'site' ? pages.slice(-PAGES) : pages;
    return last.length ? <ul className={MONO + ' ' + INDENT}>{last.map((a) => <li key={a.id} className="geo-new">{a.text}</li>)}</ul> : <Note>robots.txt, the sitemap and the pages, as anybody can open them</Note>;
  }
  const told = review?.told ?? [];
  return (
    <div className={INDENT}>
      {review && (
        <section>
          <Title right={told.filter((x) => x.text).length + ' of ' + told.length}>What AI can learn from your site</Title>
          <Meter of={told.map((x) => (x.text ? 'ok' : 'warn'))} />
          <div className="mt-[16px] grid grid-cols-1 @min-[440px]/dock:grid-cols-2 @min-[680px]/dock:grid-cols-6 gap-[8px] @min-[680px]/dock:[&>*]:col-span-2 @min-[680px]/dock:[&>*:nth-child(-n+2)]:col-span-3">
            {told.map((x) => <Fact key={x.key} name={x.name} icon={ICON[x.key]} text={x.text} />)}
          </div>
        </section>
      )}
      {pages.length > 0 && <Sections pages={pages} first={!review} />}
      <Reveal
        className="mt-[20px]"
        pieces={[
          !!review?.summary && { id: 'summary', name: 'Read the summary', body: review.summary },
        ]}
      />
    </div>
  );
}

const SIZE = 104, WIDE = 6;
/** One piece of the ring for each check. */
function Ring({ states }: { states: ('ok' | 'warn' | 'none')[] }) {
  const passed = states.filter((s) => s === 'ok').length, each = 100 / states.length, gap = states.length > 1 ? 1.8 : 0;
  return (
    <span className="relative flex-none grid place-items-center" style={{ width: SIZE, height: SIZE }}>
      <svg aria-hidden="true" width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`} fill="none" strokeWidth={WIDE} className="geo-ring absolute inset-0 -rotate-90">
        {states.map((s, i) => <circle key={i} cx={SIZE / 2} cy={SIZE / 2} r={(SIZE - WIDE) / 2} pathLength={100} stroke={s === 'ok' ? 'var(--ok)' : s === 'warn' ? 'var(--warn)' : '#2a2a2a'} strokeDasharray={`${each - gap} ${100 - each + gap}`} strokeDashoffset={-i * each} />)}
      </svg>
      <span className="text-center"><span className="block text-[28px] leading-[32px] font-medium text-text tabular-nums">{passed}</span><span className="block text-[12px] leading-[16px] text-subtle">of {states.length}</span></span>
    </span>
  );
}

/** Every check with how it went, and what only the owner can decide. */
export function Access({ report }: { report: GeoReport }) {
  const { checks, bots, busy } = report;
  return (
    <>
      {!report.audited && (report.loose.length > 0 || report.hidden.length > 0) && <div className="pb-[20px]"><Findings report={report} row="access" /></div>}
      <div className={INDENT}>
        <div className="flex flex-col @min-[520px]/dock:flex-row gap-[20px] @min-[520px]/dock:gap-[32px] @min-[520px]/dock:items-center">
          <Ring states={checks.map((c) => (!c.seen ? 'none' : c.status === 'passed' ? 'ok' : 'warn'))} />
          <ul className="m-0 p-0 list-none flex-1 min-w-0 grid grid-cols-1 @min-[680px]/dock:grid-cols-2 gap-x-[24px] gap-y-[8px] text-[13px] leading-[20px]">
            {checks.map((c) => (
              <li key={c.check} title={c.note || undefined} className="geo-row flex items-start gap-[8px]" style={{ color: !c.seen ? 'var(--subtle)' : c.status === 'passed' ? 'var(--text-2)' : 'var(--text)' }}>
                <span className="w-[14px] h-[20px] flex-none grid place-items-center">
                  {!c.seen ? <span className="w-[3px] h-[3px] rounded-full bg-[#4a4a4a]" /> : c.status === 'passed' ? <Check size={13} sw={2.4} className="geo-in text-ok" /> : <Bang size={13} className="geo-in text-warn" />}
                </span>
                <span className="min-w-0 [overflow-wrap:anywhere]">{c.name}<span className="sr-only">{c.seen ? { passed: ', passed', failed: ', failed', unknown: ', couldn’t check' }[c.status] + (c.note ? '. ' + c.note : '') : ''}</span>
                  {c.seen && c.status !== 'passed' && <span aria-hidden="true" className="block text-[12px] leading-[18px] text-subtle">{[c.status === 'failed' ? 'To fix' : 'Couldn’t check', c.note].filter(Boolean).join('. ')}</span>}
                </span>
              </li>
            ))}
          </ul>
        </div>
        {!busy && bots.length > 0 && (
          <section className="mt-[32px]">
            <Title right="Up to you">Other AI bots</Title>
            <ul className="m-0 p-0 list-none grid grid-cols-1 @min-[520px]/dock:grid-cols-3 gap-[8px]">
              {bots.map((b) => (
                <li key={b.name} className="p-[16px] rounded-[12px] bg-surface">
                  <span className="flex items-center justify-between gap-[8px] text-[14px] leading-[20px] text-text"><span className="min-w-0 truncate">{b.name}</span>{b.allowed ? <Check size={14} sw={2.4} className="flex-none text-text-2" /> : <Close size={14} className="flex-none text-subtle" />}</span>
                  <span className="block mt-[4px] text-[12px] leading-[18px] text-subtle">{b.allowed ? 'Let in' : 'Kept out'}, {b.use}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}

const STATE: Record<GeoRow['kind'], string> = { need: 'var(--warn)', ready: '#ededed', agent: '#8a8a8a', draft: '#8a8a8a', done: 'var(--ok)' };

/** The files that something was found in: one dot for each finding, and it leads there. */
export function Code({ report }: { report: GeoReport }) {
  const { review, foreign, busy, link, findings } = report;
  if (foreign) {
    return (
      <div className={INDENT + ' text-[13px] leading-[20px] text-muted'}>
        <p className="max-w-[600px]">So there are no findings about its code. Connect the repository that the site is built from, or correct the address of the site</p>
        <button onClick={() => ui.setAdding(true)} className={TEXT_BUTTON + ' mt-[8px]'}>Connect the right one</button>
      </div>
    );
  }
  if (!review && busy) return <Note>The files come when the agent is done</Note>;
  return (
    <div className={INDENT}>
      {review && (
        <ul className="m-0 p-0 list-none">
          {review.files.map((f) => {
            const cut = f.file.lastIndexOf('/') + 1;
            return (
              <li key={f.file} className="geo-new min-h-[36px] flex items-center gap-[16px]">
                <span title={f.file} className="mono min-w-0 flex-1 truncate text-[12px] leading-[20px] text-subtle">{f.file.slice(0, cut)}{busy ? <span className="text-text">{f.file.slice(cut)}</span> : <Source url={f.url}>{f.file.slice(cut)}</Source>}</span>
                <span className="flex-none flex">
                  {busy ? <span className="text-[13px] text-subtle tabular-nums">{f.findings}</span> : findings.filter((x) => x.places.some((p) => p.at === f.file)).map((x) => (
                    <button key={x.id} title={x.title} aria-label={x.title + '. ' + x.status} onClick={() => screen.show('fix', x.id)} className="geo-find w-[20px] h-[28px] grid place-items-center p-0 border-0 bg-transparent rounded-[6px]"><span className="block w-[8px] h-[8px] rounded-full" style={{ background: STATE[x.kind] }} /></button>
                  ))}
                </span>
              </li>
            );
          })}
          {!review.files.length && !busy && <li className="text-[13px] leading-[20px] text-muted">Nothing to fix in the code</li>}
        </ul>
      )}
      {!busy && (
        <Reveal
          className="mt-[16px]"
          pieces={[{
            id: 'about', name: 'About this reading', hint: review?.commit, body: (
              <List>
                {review && <Said k="When">{review.when}</Said>}
                {review && review.leftOut > 0 && <Said k="Left out">{review.leftOut} {review.leftOut === 1 ? 'finding that' : 'findings that'} didn’t check out</Said>}
                {link && <Said k="Run"><Source url={link}>Open it on GitHub</Source></Said>}
              </List>
            ),
          }]}
        />
      )}
    </div>
  );
}
