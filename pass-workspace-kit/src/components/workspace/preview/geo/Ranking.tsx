'use client';
import { useId, type ReactNode } from 'react';
import { screen, useScreen, type Kind } from '@/lib/geo-screen';
import type { RowId } from '@/lib/view/acts';
import { Fold, useShift } from '../../Fold';
import { Chevron } from '../../icons';
import { Bar, Tile, TEXT_BUTTON } from './parts';
import { Fit } from './Reveal';

/** Before somebody asks for all of them. */
const FEW = 6;
const COLOR = { rival: '#ededed', place: '#8a8a8a', other: '#4a4a4a' };
const KINDS: [Kind, string][] = [['rival', 'Competitors'], ['place', 'Places to be listed']];
const GRID = 'grid items-center gap-x-[12px] grid-cols-[20px_minmax(0,112px)_minmax(0,1fr)_20px_14px] @min-[520px]/dock:grid-cols-[20px_minmax(0,184px)_minmax(0,1fr)_20px_14px]';

/** `id`: what is open in the row. */
export type Site = { id: string; name: string; count: number; kinds: Kind[] };

/** Other sites by how often they come up, with the own one above them. Each of them opens. */
export function Ranking<S extends Site>({ id, row, sites, own, filters = true, heats = false, said, note, inside }: {
  /** The whole of it, for what leads here. */ id: string; row: RowId; sites: S[]; /** How often the own one does. */ own: number; filters?: boolean;
  /** Its way is lit in the drawing. */ heats?: boolean; /** “named in 2 of 9 answers”. */ said: (count: number) => string; /** Under the list. */ note: ReactNode; inside: (s: S) => ReactNode;
}) {
  const kind = useScreen((s) => s.kinds[id] ?? null);
  const all = useScreen((s) => !!s.parts[id]);
  const of = (k: Kind) => sites.filter((s) => s.kinds.includes(k)).length;
  const wanted = kind && of(kind) ? kind : null;
  const some = sites.filter((s) => !wanted || s.kinds.includes(wanted));
  const shown = all ? some : some.slice(0, FEW);
  const most = Math.max(1, own, ...sites.map((s) => s.count));
  const list = useShift<HTMLUListElement>(shown.map((s) => s.id).join());
  const buttons: [Kind | null, string, number][] = [[null, 'All', sites.length], ...KINDS.map(([k, name]): [Kind, string, number] => [k, name, of(k)])];
  return (
    <>
      {filters && (
        <div role="group" aria-label="Show" className="mb-[12px] flex flex-wrap gap-[8px]">
          {buttons.filter(([k, , n]) => !k || n).map(([k, name, n]) => (
            <button key={name} onClick={() => screen.filter(id, k)} aria-pressed={wanted === k} className="geo-pick h-[32px] px-[12px] rounded-[8px] border-0 flex items-center gap-[8px] text-[13px] font-medium whitespace-nowrap">
              {k && <span aria-hidden="true" className="w-[8px] h-[8px] rounded-[2px]" style={{ background: COLOR[k] }} />}{name}<span className="font-normal text-subtle tabular-nums">{n}</span>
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
        <ul ref={list} className="m-0 p-0 list-none">{shown.map((s) => <Line key={s.id} s={s} row={row} part={s.count / most} said={said(s.count)} heats={heats}>{inside(s)}</Line>)}</ul>
      </Fit>
      <div className="mt-[8px] flex flex-wrap items-center justify-between gap-x-[16px] gap-y-[4px] text-[13px] leading-[20px] text-subtle">
        <span>{note}</span>
        {some.length > FEW && <button onClick={() => screen.togglePart(id, all)} aria-expanded={all} className={TEXT_BUTTON}>{all ? 'Show fewer' : 'Show all ' + some.length}</button>}
      </div>
    </>
  );
}

function Line({ s, row, part, said, heats, children }: { s: Site; row: RowId; part: number; said: string; heats: boolean; children: ReactNode }) {
  const open = useScreen((x) => x.item === s.id);
  const body = useId();
  const heat = heats ? { onPointerEnter: () => screen.heat(s.id), onPointerLeave: () => screen.heat(null) } : {};
  return (
    <li data-item={s.id} className="geo-new">
      <button
        onClick={() => screen.toggleItem(row, s.id, open)} aria-expanded={open} aria-controls={body} aria-label={s.name + ', ' + said + (s.kinds.includes('rival') ? ', competitor' : '') + (s.kinds.includes('place') ? ', you can be listed there' : '')} {...heat}
        className={'geo-bar group w-[calc(100%+24px)] -mx-[12px] px-[12px] h-[40px] rounded-[8px] border-0 text-left text-[14px] leading-[20px] ' + GRID}
      >
        <Tile name={s.name} />
        <span className={'geo-row truncate ' + (open ? 'text-text' : 'text-text-2 group-hover:text-text')}>{s.name}</span>
        <Bar part={part} color={COLOR[s.kinds[0] ?? 'other']} />
        <span className="text-right text-[13px] text-muted tabular-nums">{s.count}</span>
        <Chevron size={14} className={'geo-turn text-subtle ' + (open ? 'rotate-90' : '')} />
      </button>
      <Fold id={body} open={open} lazy>
        <div className="pt-[8px] pb-[20px] pl-[32px] flex flex-col gap-[16px] text-[13px] leading-[20px] text-muted">{children}</div>
      </Fold>
    </li>
  );
}

/** The questions that a site comes up for, by their numbers. Each leads to its question. */
export function Asked({ children, of }: { children: ReactNode; of: { key: string; n: number; text: string; go: () => void }[] }) {
  if (!of.length) return null;
  return (
    <span className="flex flex-wrap items-center gap-[6px]"><span className="mr-[6px] text-subtle">{children}</span>
      {of.map((q) => <button key={q.key} title={q.text} aria-label={'Question ' + q.n + ': ' + q.text} onClick={q.go} className="geo-pick min-w-[28px] h-[28px] px-[8px] rounded-[8px] border-0 text-[13px] tabular-nums">{q.n}</button>)}
    </span>
  );
}
