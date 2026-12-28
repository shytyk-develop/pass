'use client';
import { useId, useState } from 'react';
import { useAction } from '@/lib/action';
import { typed } from '@/lib/audit';
import { screen, useScreen } from '@/lib/geo-screen';
import { api, ui, useWorkspace } from '@/lib/store';
import type { GeoReport, GeoRow } from '@/lib/view/geo';
import { ActionButton } from '../../ActionButton';
import { Fold, Lines, useShift } from '../../Fold';
import { Check, Chevron } from '../../icons';
import { Host, INDENT, List, Said, Source, TEXT_BUTTON } from './parts';
import { Reveal } from './Reveal';

const COLOR: Record<GeoRow['kind'], string> = { need: 'text-warn', ready: 'text-text-2', agent: 'text-muted', draft: 'text-muted', done: 'text-muted' };

/** Where the keyboard goes on once the line that it was in is gone. */
const focusOn = (line: string) => requestAnimationFrame(() => document.querySelector<HTMLElement>(`#dock-window ${line} button`)?.focus());

/** What is in the way, first what waits for the person. `row`: where the list is. */
export function Findings({ report, row }: { report: GeoReport; row: 'fix' | 'access' }) {
  const list = useShift<HTMLUListElement>(report.findings.map((r) => r.id).join());
  return (
    <>
      <ul ref={list} className="m-0 p-0 list-none">
        {report.findings.map((r) => <Finding key={r.id} r={r} row={row} report={report} />)}
      </ul>
      {report.hidden.length > 0 && <Hidden rows={report.hidden} row={row} />}
    </>
  );
}

/** What the owner has called not relevant. */
function Hidden({ rows, row }: { rows: GeoRow[]; row: 'fix' | 'access' }) {
  const [open, setOpen] = useState(false);
  const body = useId();
  return (
    <div data-hidden className={'pt-[8px] ' + INDENT}>
      <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={body} className={TEXT_BUTTON + ' h-[32px] flex items-center gap-[6px] !text-muted hover:!text-text tabular-nums'}>
        Hidden: {rows.length}<Chevron size={12} className={'geo-turn flex-none ' + (open ? 'rotate-90' : '')} />
      </button>
      <Fold id={body} open={open} lazy live>
        <p className="pt-[4px] text-[13px] leading-[20px] text-subtle">No agent fixes these, and the next audit leaves them out unless there is something new in them</p>
        <ul className="m-0 pt-[8px] pb-[8px] px-0 list-none">
          {rows.map((r) => <HiddenOne key={r.id} r={r} row={row} />)}
        </ul>
      </Fold>
    </div>
  );
}

function HiddenOne({ r, row }: { r: GeoRow; row: 'fix' | 'access' }) {
  const { status, error, start } = useAction();
  const back = async () => {
    await api?.hideFinding(r.id, false);
    screen.show(row, r.id);
    focusOn(`[data-item="${CSS.escape(r.id)}"]`);
  };
  return (
    <li className="py-[8px] flex flex-wrap items-start justify-between gap-x-[16px] gap-y-[4px] text-[13px] leading-[20px]">
      <span className="min-w-0 basis-[160px] flex-1">
        <span className="block text-text-2 [overflow-wrap:anywhere]">{r.title}</span>
        {r.where && <span className={'block text-[12px] leading-[18px] text-subtle [overflow-wrap:anywhere] ' + (r.where.startsWith('On the') ? '' : 'mono')}>{r.where}</span>}
      </span>
      <button onClick={() => void start(back)} aria-disabled={status === 'busy' || undefined} aria-label={'Show again: ' + r.title} className={TEXT_BUTTON + ' flex-none'}>{status === 'busy' ? 'Showing…' : 'Show again'}</button>
      {error && <p role="alert" className="w-full text-warn [overflow-wrap:anywhere]">{error}</p>}
    </li>
  );
}

/** It is out of the list then, and no agent gets it. */
function NotRelevant({ r }: { r: GeoRow }) {
  const { status, error, start } = useAction();
  const hide = async (next: string | undefined) => {
    await api?.hideFinding(r.id, true);
    const { geoPicked } = useWorkspace.getState();
    if (geoPicked?.includes(r.id)) ui.pickFindings(geoPicked.filter((id) => id !== r.id));
    focusOn(next ? `[data-item="${CSS.escape(next)}"]` : '[data-hidden]');
  };
  return (
    <div className="flex flex-wrap items-center gap-x-[16px] gap-y-[4px] text-[13px] leading-[20px]">
      <button
        onClick={(e) => {
          const line = e.currentTarget.closest('li'), near = (line?.nextElementSibling ?? line?.previousElementSibling) as HTMLElement | null | undefined;
          void start(() => hide(near?.dataset.item));
        }}
        aria-disabled={status === 'busy' || undefined} aria-label={'Not relevant: ' + r.title} className={TEXT_BUTTON + ' !text-muted hover:!text-text'}
      >{status === 'busy' ? 'Hiding…' : 'Not relevant'}</button>
      {error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </div>
  );
}

function Finding({ r, row, report }: { r: GeoRow; row: 'fix' | 'access'; report: GeoReport }) {
  const open = useScreen((s) => s.item === r.id);
  const body = useId();
  const heat = report.busy ? {} : { onPointerEnter: () => screen.heat(r.id), onPointerLeave: () => screen.heat(null), onFocus: () => screen.heat(r.id), onBlur: () => screen.heat(null) };
  return (
    <li data-item={r.id} className="geo-new">
      <div {...heat} className="group relative pl-[16px] pr-[16px] @min-[520px]/dock:px-[28px] py-[8px] flex items-start">
        {/* The whole line opens. The tick lies above it. */}
        <button onClick={() => screen.toggleItem(row, r.id, open)} aria-expanded={open} aria-controls={body} aria-label={r.title + '. ' + r.status} className="absolute inset-0 border-0 bg-transparent" />
        <span className="w-[26px] h-[22px] flex-none flex items-center"><Sign r={r} picked={report.picked} /></span>
        <span className="min-w-0 flex-1">
          <Lines open={open} lines={1} className={'geo-row text-[14px] leading-[22px] ' + (open ? 'text-text' : 'text-text-2 group-hover:text-text')}>{r.title}</Lines>
          {r.where && <span className={'block text-[12px] leading-[18px] text-subtle truncate ' + (r.where.startsWith('On the') ? '' : 'mono')}>{r.where}</span>}
        </span>
        <span className={'flex-none pl-[16px] text-[13px] leading-[22px] ' + COLOR[r.kind]}>{r.status}</span>
      </div>
      <Fold id={body} open={open} lazy><div className={'pt-[8px] pb-[24px] flex flex-col gap-[24px] ' + INDENT}><Body r={r} report={report} row={row} /></div></Fold>
    </li>
  );
}

function Sign({ r, picked }: { r: GeoRow; picked: string[] }) {
  if (r.kind === 'need') return <span className="block w-[6px] h-[6px] ml-[4px] rounded-full bg-warn" />;
  if (r.kind !== 'ready') return <Check size={14} sw={2.4} className={r.kind === 'agent' || r.status.startsWith('Merged') ? 'text-subtle' : 'text-ok'} />;
  const { full, canPick } = r;
  return (
    <label title={full ? 'Enough for one request' : undefined} className="relative -m-[9px] p-[9px] grid cursor-pointer has-disabled:cursor-default">
      <input
        type="checkbox" checked={r.picked} disabled={full || !canPick} aria-label={'Fix: ' + r.title}
        onChange={(e) => ui.pickFindings(e.target.checked ? [...picked, r.id] : picked.filter((x) => x !== r.id))}
        className="ease peer col-start-1 row-start-1 appearance-none m-0 w-[15px] h-[15px] rounded-[4px] border border-[#5a5a5a] bg-transparent checked:bg-accent checked:border-accent disabled:opacity-40 cursor-[inherit] outline-none focus-visible:shadow-[0_0_0_2px_var(--bg),0_0_0_4px_var(--text)]"
      />
      <Check size={11} sw={3.2} className="col-start-1 row-start-1 m-[2px] text-on-accent opacity-0 peer-checked:opacity-100 pointer-events-none" />
    </label>
  );
}

function Body({ r, report, row }: { r: GeoRow; report: GeoReport; row: 'fix' | 'access' }) {
  const { request } = r;
  const quoted = r.places.some((p) => p.quote);
  return (
    <>
      <Reveal
        start="why"
        pieces={[
          { id: 'why', name: 'Why it matters', body: <>{r.why}<span className="block mt-[6px] text-[13px] text-subtle">{r.level}</span></> },
          { id: 'fix', name: r.yours ? 'What to do' : 'How to fix it', body: r.fix },
          r.places.length > 0 && {
            id: 'where', name: quoted ? 'How it is now' : 'Where', hint: r.places.length > 1 ? r.places.length : undefined, body: (
              <ul className="m-0 p-0 list-none flex flex-col gap-[8px]">
                {r.places.map((p, i) => (
                  <li key={i} className={quoted ? 'p-[12px] rounded-[8px] bg-surface' : ''}>
                    {p.quote && <span className="mono block text-[12px] leading-[20px] text-text-2">{p.quote}</span>}
                    {/* One place is named above already, but the link to it is here. */}
                    <span className="block text-[12px] leading-[20px] text-subtle">{p.url ? <Source url={p.url}>{p.at}</Source> : p.at + ' · not there yet'}</span>
                  </li>
                ))}
              </ul>
            ),
          },
          r.sources.length > 0 && {
            id: 'seen', name: 'Who does it better', hint: r.sources.length, body: (
              <ul className="m-0 p-0 list-none flex flex-col gap-[12px]">{r.sources.map((x, i) => <li key={i}><Host url={x.url} /><span className="block text-[13px] leading-[20px] text-muted">{x.note}</span></li>)}</ul>
            ),
          },
        ]}
      />
      {r.ask.length > 0 && (r.kind === 'need' || r.kind === 'ready') && <Answers key={r.ask.join('\n')} r={r} row={row} next={report.findings.find((x) => x.kind === 'need' && !x.yours && x.id !== r.id)?.id ?? null} />}
      {r.ask.length > 0 && r.kind !== 'need' && r.kind !== 'ready' && r.answers.some(Boolean) && (
        <List>{r.ask.map((q, i) => r.answers[i] && <Said key={i} k={i ? '' : 'You said'}><span className="text-subtle">{q}</span> {r.answers[i]}</Said>)}</List>
      )}
      {(request || r.again) && (
        <div className="flex flex-wrap items-center gap-x-[16px] gap-y-[6px] text-[13px] leading-[20px] text-muted">
          {r.kind === 'done' && <p>Published. The next full audit looks again</p>}
          {request && <button onClick={() => void api?.openRequest(request)} className={TEXT_BUTTON}>{r.kind === 'agent' ? 'Show the work' : 'Show the change'}</button>}
          {r.again && !report.hold && <button onClick={() => api?.fixFindings([r.id], 'Fix: ' + r.title)} className={TEXT_BUTTON + ' !text-muted hover:!text-text'}>Start it again</button>}
        </div>
      )}
      {r.canHide && <NotRelevant r={r} />}
    </>
  );
}

/** What an agent cannot know. It fixes the problem once it does: nothing is made up. */
function Answers({ r, row, next }: { r: GeoRow; row: 'fix' | 'access'; /** The one that waits after this one. */ next: string | null }) {
  const { status, error, start } = useAction();
  const kept = r.id + '\n' + r.ask.join('\n'); // other questions want other answers
  const [answers, setAnswers] = useState(() => r.ask.map((_, i) => typed.answers.get(kept)?.[i] ?? r.answers[i] ?? ''));
  const type = (next: string[]) => { typed.answers.set(kept, next); setAnswers(next); };
  const same = answers.every((a, i) => a.trim() === (r.answers[i] ?? ''));
  const empty = !answers.some((a) => a.trim());
  const save = async () => {
    await api?.answerFinding(r.id, answers.map((a) => a.trim()));
    typed.answers.delete(kept);
    // Whoever has chosen by hand has now chosen this one too.
    const { geoPicked } = useWorkspace.getState();
    if (geoPicked && !geoPicked.includes(r.id)) ui.pickFindings([...geoPicked, r.id]);
  };
  // Then the next one that waits, unless something else was opened meanwhile.
  const go = (ok: boolean) => {
    if (!ok || useScreen.getState().item !== r.id) return;
    screen.show(row, next);
  };
  return (
    <form className="flex flex-col gap-[16px]" onSubmit={(e) => { e.preventDefault(); if (!same && !empty) void start(save, go); }}>
      {r.ask.map((question, i) => (
        <label key={i} className="flex flex-col">
          <span className="text-[13px] leading-[20px] text-text-2 [overflow-wrap:anywhere]">{question}</span>
          <input value={answers[i]} maxLength={500} onChange={(e) => type(answers.map((a, j) => (j === i ? e.target.value : a)))} className="geo-field h-[36px] px-0 rounded-none text-[14px] text-text" autoComplete="off" />
        </label>
      ))}
      <div className="flex flex-wrap items-center gap-x-[16px] gap-y-[8px] text-[13px] leading-[20px]">
        <ActionButton type="submit" status={status} disabled={status === 'idle' && (same || empty)} busy="Saving…" done="Saved" failed="Not saved">Save answers</ActionButton>
        {error ? <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p> : <p className="text-subtle">Empty answers are left out</p>}
      </div>
    </form>
  );
}
