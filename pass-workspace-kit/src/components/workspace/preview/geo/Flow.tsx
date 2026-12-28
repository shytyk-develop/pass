'use client';
import { useId, type ReactNode } from 'react';
import { useAction } from '@/lib/action';
import { screen, useScreen } from '@/lib/geo-screen';
import { plural } from '@/lib/format';
import { useNow } from '@/lib/now';
import { api } from '@/lib/store';
import type { ApiGeo } from '@/lib/engine/client';
import type { GeoReport, RowState, RowVM, Stage } from '@/lib/view/geo';
import { Fold, useShift } from '../../Fold';
import { Bang, Check, Chevron, Spinner } from '../../icons';
import { Answers } from './Answers';
import { Competitors } from './Competitors';
import { Access, Code, SiteFacts } from './Facts';
import { Findings } from './Findings';
import { Places } from './Google';
import { INDENT, Note, SIDE, TEXT_BUTTON } from './parts';
import { Questions } from './Questions';

const SIGN: Record<RowState, ReactNode> = {
  wait: <span className="block w-[3px] h-[3px] ml-[5px] rounded-full bg-[#5a5a5a]" />, run: <Spinner size={14} />, ok: <Check size={14} sw={2.4} className="text-ok" />,
  warn: <Bang size={14} className="text-warn" />, skip: <span className="block w-[8px] h-[1.5px] ml-[3px] rounded-full bg-[#5a5a5a]" />,
};
const SAID: Record<RowState, string> = { wait: 'waiting', run: 'going on', ok: 'done', warn: 'needs a look', skip: 'left out' };

/** “40 s”, “3 min”: so long already. */
function Since({ at }: { at: number }) {
  const s = Math.max(0, useNow(true) - at) / 1000;
  return <span className="tabular-nums">{s < 60 ? Math.floor(s) + ' s' : Math.floor(s / 60) + ' min'}</span>;
}

/** The steps of an audit, and afterwards the parts of its report: the same rows. One is open at a time. */
export function Flow({ report, geo, change }: { report: GeoReport; geo: ApiGeo; change: () => void }) {
  const chosen = useScreen((s) => s.row);
  const open = chosen === undefined ? report.auto : chosen;
  const list = useShift<HTMLDivElement>(report.rows.map((r) => r.id).join());
  return (
    <div ref={list} data-live={report.busy} className="border-t border-line-soft">
      {report.rows.map((r) => <Row key={r.id} r={r} open={open === r.id && r.state !== 'wait'} live={report.busy || (r.id === 'answers' && r.state === 'run')}>{inside(r, report, geo, change)}</Row>)}
    </div>
  );
}

/** With a key of Olostep there are three steps in this row. */
const Stages = ({ of }: { of: Stage[] }) => (
  <ol className={'m-0 list-none flex flex-col gap-[8px] text-[13px] leading-[20px] ' + INDENT}>
    {of.map((s) => (
      <li key={s.id} className="flex items-center">
        <span aria-hidden="true" className="w-[26px] flex-none flex items-center">{SIGN[s.state]}</span>
        <span className={'flex-1 ' + (s.state === 'wait' ? 'text-subtle' : 'text-text-2')}>{s.name}<span className="sr-only">, {SAID[s.state]}</span></span>
        <span className="text-muted tabular-nums">{s.since ? <Since at={s.since} /> : s.right}</span>
      </li>
    ))}
  </ol>
);

function inside(r: RowVM, report: GeoReport, geo: ApiGeo, change: () => void): ReactNode {
  const { research, busy } = report;
  switch (r.id) {
    case 'site': return report.review || report.pages.length || busy ? <SiteFacts report={report} /> : null;
    case 'access': return report.checks.length && !report.shut ? <Access report={report} /> : !report.audited && (report.loose.length || report.hidden.length) ? <Findings report={report} row="access" /> : null;
    case 'questions': return research || !busy ? <Questions r={research || null} report={report} geo={geo} change={change} /> : r.state === 'run' ? (
      <div className="flex flex-col gap-[16px]">
        {report.stages.length > 0 && <Stages of={report.stages} />}
        {report.google ? <div className={INDENT}><Places google={report.google} now={report.now} /></div> : !report.stages.length && <Note>The questions and their answers come together, when the search is done</Note>}
      </div>
    ) : null;
    case 'answers': return report.answers && <Answers v={report.answers} olostep={geo.olostep} now={report.now} />;
    case 'competitors': return research && <Competitors r={research} busy={busy} />;
    case 'code': return report.review || report.foreign || report.link || busy ? <Code report={report} /> : null;
    case 'fix': return report.findings.length || report.hidden.length ? <Findings report={report} row="fix" /> : null;
  }
}

function Row({ r, open, live, children }: { r: RowVM; open: boolean; live: boolean; children: ReactNode }) {
  const body = useId();
  const can = r.state !== 'wait' && !!children;
  const shown = open && can;
  return (
    <section data-row={r.id} className="border-b border-line-soft">
      <h3 className="m-0">
        <button
          onClick={() => { if (can) screen.toggleRow(r.id, shown); }} aria-expanded={can ? shown : undefined} aria-controls={can ? body : undefined} aria-disabled={!can || undefined}
          className={'group w-full h-[48px] border-0 bg-transparent text-left flex items-center aria-disabled:cursor-default ' + SIDE}
        >
          <span aria-hidden="true" className="w-[26px] flex-none flex items-center">{SIGN[r.state]}</span>
          <span className={'geo-row min-w-0 flex-1 truncate text-[15px] leading-[22px] font-medium ' + (r.state === 'wait' ? 'text-subtle' : r.state === 'run' || shown ? 'text-text' : 'text-text-2 group-hover:text-text')}>{r.name}<span className="sr-only">, {SAID[r.state]}</span></span>
          <span className={'flex-none pl-[16px] text-[13px] leading-[20px] tabular-nums @max-[279px]/dock:sr-only ' + (r.asks ? 'text-warn' : 'text-muted')}>{r.since ? <Since at={r.since} /> : r.right}</span>
          <Chevron size={14} className={'geo-turn flex-none ml-[12px] text-subtle ' + (can ? 'group-hover:text-text ' : 'opacity-0 ') + (shown ? 'rotate-90' : '')} />
        </button>
      </h3>
      {(r.reason || r.retry) && <Reason r={r} retry={r.retry} />}
      <Fold id={body} open={shown} lazy live={live}>
        <div className="pt-[4px] pb-[12px]">
          {r.older && <div className="mb-[12px]"><Note>From an earlier audit</Note></div>}
          {children}
        </div>
      </Fold>
    </section>
  );
}

/** Why a step did not get to its end. What is ready stays, so only the rest is done again. */
function Reason({ r, retry }: { r: RowVM; retry: RowVM['retry'] }) {
  const { status, error, start } = useAction();
  return (
    <div className={INDENT + ' pb-[14px] -mt-[4px] text-[13px] leading-[20px] text-muted'}>
      {r.reason && <p className="max-w-[600px] [overflow-wrap:anywhere]">{r.reason}</p>}
      {retry && <button onClick={() => void start(() => (retry.what === 'audit' ? api?.retryAudit() : api?.retryAnswers(retry.credits)))} aria-disabled={status === 'busy' || undefined} className={TEXT_BUTTON + ' mt-[6px]'}>{status === 'busy' ? 'Starting…' : retry.credits ? 'Try again, up to ' + plural(retry.credits, 'credit') : 'Try again'}</button>}
      {error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </div>
  );
}
