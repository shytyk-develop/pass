'use client';
import { useId, type ReactNode } from 'react';
import { useAction } from '@/lib/action';
import { screen, useScreen } from '@/lib/geo-screen';
import { useNow } from '@/lib/now';
import { api } from '@/lib/store';
import type { GeoReport, RowState, RowVM } from '@/lib/view/geo';
import { Fold, useShift } from '../../Fold';
import { Bang, Check, Chevron, Spinner } from '../../icons';
import { Competitors } from './Competitors';
import { Access, Code, SiteFacts } from './Facts';
import { Findings } from './Findings';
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

/** The steps of an audit, and afterwards the parts of its report: the same six rows. One is open at a time. */
export function Flow({ report, change }: { report: GeoReport; change: () => void }) {
  const chosen = useScreen((s) => s.row);
  const open = chosen === undefined ? report.auto : chosen;
  const list = useShift<HTMLDivElement>(report.rows.map((r) => r.id).join());
  return (
    <div ref={list} data-live={report.busy} className="border-t border-line-soft">
      {report.rows.map((r) => <Row key={r.id} r={r} open={open === r.id && r.state !== 'wait'} live={report.busy}>{inside(r, report, change)}</Row>)}
    </div>
  );
}

function inside(r: RowVM, report: GeoReport, change: () => void): ReactNode {
  const { research, busy } = report;
  switch (r.id) {
    case 'site': return report.review || report.pages.length || busy ? <SiteFacts report={report} /> : null;
    case 'access': return report.checks.length && !report.shut ? <Access report={report} /> : report.loose.length ? <Findings report={report} row="access" /> : null;
    case 'questions': return research ? <Questions r={research} busy={busy} change={change} /> : r.state === 'run' ? <Note>The questions and their answers come together, when the search is done</Note> : null;
    case 'competitors': return research && <Competitors r={research} busy={busy} />;
    case 'code': return report.review || report.foreign || report.link || busy ? <Code report={report} /> : null;
    case 'fix': return report.findings.length ? <Findings report={report} row="fix" /> : null;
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
          <span className={'flex-none pl-[16px] text-[13px] leading-[20px] tabular-nums ' + (r.asks ? 'text-warn' : 'text-muted')}>{r.since ? <Since at={r.since} /> : r.right}</span>
          <Chevron size={14} className={'geo-turn flex-none ml-[12px] text-subtle ' + (can ? 'group-hover:text-text ' : 'opacity-0 ') + (shown ? 'rotate-90' : '')} />
        </button>
      </h3>
      {(r.reason || r.retry) && <Reason r={r} />}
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
function Reason({ r }: { r: RowVM }) {
  const { status, error, start } = useAction();
  return (
    <div className={INDENT + ' pb-[14px] -mt-[4px] text-[13px] leading-[20px] text-muted'}>
      {r.reason && <p className="max-w-[600px] [overflow-wrap:anywhere]">{r.reason}</p>}
      {r.retry && <button onClick={() => void start(() => api?.retryAudit())} aria-disabled={status === 'busy' || undefined} className={TEXT_BUTTON + ' mt-[6px]'}>{status === 'busy' ? 'Starting…' : 'Try again'}</button>}
      {error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </div>
  );
}
