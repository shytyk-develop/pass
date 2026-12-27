'use client';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { FAILED, useAction } from '@/lib/action';
import { api, ui, useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { geoView, type GeoReport } from '@/lib/view/geo';
import { ActionButton } from '../ActionButton';
import { GitHubMark, Warn } from '../icons';
import { Swap } from '../Swap';
import { Empty } from './Empty';
import { AuditForm } from './geo/AuditForm';
import { Findings, Rest } from './geo/Findings';
import { Competitors, Questions } from './geo/Market';
import { HONEST, SIDE } from './geo/parts';
import { Steps } from './geo/Steps';
import { QUIET } from './WindowParts';

/** How AI search sees the site. The head and the foot stay where they are, and only what is between them scrolls. */
export function GeoWindow() {
  const v = useView(geoView);
  const { report } = v;
  const site = v.site;
  // The form before an audit belongs to one site.
  const [asking, setAsking] = useState<string | null>(null);
  const form = asking !== null && asking === site && !!v.geo?.address;
  const stage = form ? 'form' : !v.geo ? 'asking' : v.going ? 'auditing' : report ? (report.canFix ? 'fix' : 'report') : v.running ? 'checking' : 'start';
  useEffect(() => {
    // The button that was pressed may be gone now. The window takes the focus, so that the keyboard goes on from here.
    if (document.activeElement === document.body) document.getElementById('dock-window')?.focus({ preventScroll: true });
  }, [stage]);
  return (
    <>
      <span role="status" className="sr-only">{report && !v.running && !v.going ? report.title : ''}</span>
      {form && v.geo ? <AuditForm key={site} site={site} customers={v.geo.customers} closed={v.closed} done={() => setAsking(null)} /> : <Inside v={v} audit={() => setAsking(site)} />}
    </>
  );
}

const Alert = ({ children }: { children: string }) => <p role="alert" className="text-center text-[#ff8589] [overflow-wrap:anywhere]">{children}</p>;
const PRIMARY = 'ease h-[36px] px-[14px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold whitespace-nowrap';

function Inside({ v, audit }: { v: ReturnType<typeof geoView>; audit: () => void }) {
  const { status, error, start } = useAction();
  const check = () => void start(() => api?.checkGeo());
  const look = () => void start(async () => { await api?.askGeo(); if (useWorkspace.getState().geoError) throw FAILED; });
  // Reading the site takes longer than the answer to the press.
  const checking = v.running && status !== 'failed' ? 'busy' : status;
  const trouble = error || v.waits || (v.running || v.going ? '' : v.error) || '';
  const promise = <p className="text-center text-[13px] leading-[20px] text-subtle">{HONEST}</p>;

  if (!v.site) return <Empty picture="geo" title="No site yet">Connect a site first</Empty>;
  if (!v.geo) {
    return (
      <Empty
        picture="geo" title={<Swap text={v.waits ? 'Pass did not answer' : 'Looking up the last check'} glow={!v.waits} />}
        action={v.waits && <ActionButton look="plain" status={status} onClick={look} busy="Looking…" done="Found it" failed="No answer">Try again</ActionButton>}
      >
        {v.waits && <span role="alert">{v.waits}</span>}
      </Empty>
    );
  }
  if (!v.report) {
    if (v.running) return <Empty picture="geo" title={<Swap text={'Checking ' + v.host} glow />}>Pass opens robots.txt, the sitemap and up to 11 pages. It takes up to two minutes</Empty>;
    if (!v.geo.address) {
      return (
        <Empty picture="geo" title="This site has no address" action={<button onClick={() => ui.setAdding(true)} className={QUIET}>Add the address</button>}>
          Choose the site in the list and enter the address that visitors use
        </Empty>
      );
    }
    return (
      <Empty
        picture="geo" title="How does AI search see this site?" foot={promise}
        action={(
          <>
            <div className="flex flex-wrap justify-center gap-[8px]">
              <button onClick={audit} className={PRIMARY}>Run full audit</button>
              <ActionButton look="plain" status={checking} onClick={check} busy="Checking…" done="Started" failed="Not started">Only check the site</ActionButton>
            </div>
            {trouble && <Alert>{trouble}</Alert>}
          </>
        )}
      >
        Claude looks at who gets named instead of you, and at what your site leaves out. The check alone needs no AI and costs nothing
      </Empty>
    );
  }

  const { report } = v;
  if (report.closed !== null && !report.audited) {
    return (
      <Empty
        picture="geo" title={<Swap text={v.running ? 'Checking ' + v.host : 'The site didn’t open'} glow={v.running} />} foot={promise}
        action={<><ActionButton look="plain" status={checking} onClick={check} busy="Checking…" done="Checked" failed="Not checked">Check again</ActionButton>{trouble && <Alert>{trouble}</Alert>}</>}
      >
        {report.closed && <span className="block">{report.closed}</span>}
        <span className="block text-subtle">{report.when}</span>
      </Empty>
    );
  }
  const clear = report.clear && !report.audited;
  return (
    <div className="@container relative h-full flex flex-col">
      {clear && <Empty picture="geo" title="Nothing to fix" below={<Rest report={report} site={v.site} />}>Search crawlers can open, read and quote this site</Empty>}
      <div className="relative flex-none p-[12px] pr-[56px] @min-[540px]/dock:pl-[20px] border-b border-line-soft bg-bg flex flex-wrap items-start gap-x-[16px] gap-y-[8px]">
        <div className="flex-1 min-w-[190px]">
          <h2 className="text-[16px] leading-[24px] font-medium [overflow-wrap:anywhere]"><Swap text={report.title} glow={v.going} /></h2>
          <p className="text-[13px] leading-[20px] text-muted tabular-nums">{report.sub}</p>
        </div>
        <div className="flex flex-wrap items-center gap-[8px]">
          {report.link && <a href={report.link} target="_blank" rel="noopener noreferrer" aria-label="The run on GitHub" title="The run on GitHub" className={QUIET + ' !px-[9px]'}><GitHubMark size={14} /></a>}
          {v.going ? <Stop stopping={!!report.run?.stopping} /> : (
            <>
              <ActionButton size="s" look="plain" status={checking} onClick={check} busy="Checking…" done="Checked" failed="Not checked">Check again</ActionButton>
              <button onClick={audit} className={PRIMARY + ' !h-[32px] !px-[12px]'}>Run full audit</button>
            </>
          )}
        </div>
        {trouble && <p role="alert" className="basis-full text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">{trouble}</p>}
      </div>
      {report.audited ? <Audit key={v.site} report={report} site={v.site} /> : (
        <>
          {!clear && <div className={BODY}><Findings report={report} site={v.site} /></div>}
          {report.canFix && <Foot report={report} />}
        </>
      )}
    </div>
  );
}

const BODY = 'flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain';

function Stop({ stopping }: { stopping: boolean }) {
  const { status, error, start } = useAction();
  return (
    <>
      <ActionButton size="s" look="plain" status={stopping && status !== 'failed' ? 'busy' : status} onClick={() => void start(() => api?.stopAudit())} busy="Stopping…" done="Stopping" failed="Not stopped">Stop</ActionButton>
      {error && <p role="alert" className="basis-full text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">{error}</p>}
    </>
  );
}

type Tab = 'findings' | 'competitors' | 'questions';

/** The steps of the audit, and what it has found so far in three tabs. */
function Audit({ report, site }: { report: GeoReport; site: string }) {
  const { research, run } = report;
  const [tab, setTab] = useState<Tab>('findings');
  const list = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const looked = run?.steps.find((s) => s.id === 'research')?.state;
  const tabs: { id: Tab; name: string; count: number | null }[] = [
    { id: 'findings', name: 'Findings', count: report.some ? (report.review?.rows.length ?? 0) + report.rows.length : null },
    { id: 'competitors', name: 'Competitors', count: research?.competitors.length ?? null }, { id: 'questions', name: 'Questions', count: research?.questions.length ?? null },
  ];
  const at = tabs.findIndex((t) => t.id === tab);
  const show = (id: Tab) => { setTab(id); body.current?.scrollTo({ top: 0 }); };
  const onKey = (e: KeyboardEvent) => {
    const side = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!side || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    const to = (at + side + tabs.length) % tabs.length;
    show(tabs[to].id);
    list.current?.querySelectorAll<HTMLElement>('[role=tab]')[to]?.focus();
  };
  const later = looked === 'skipped' ? 'This audit went on without its research. Findings says why' : looked === 'failed' || looked === 'stopped' ? 'The research didn’t finish, so there is nothing here yet. Findings says why'
    : run?.status === 'running' ? 'This comes with the research' : 'There is no research yet';
  return (
    <>
      <div ref={list} role="tablist" aria-label="Parts of the report" onKeyDown={onKey} className={SIDE + ' flex-none border-b border-line-soft bg-bg flex gap-[16px] @min-[540px]/dock:gap-[24px]'}>
        {tabs.map((t) => (
          <button
            key={t.id} type="button" role="tab" id={'geo-tab-' + t.id} aria-selected={t.id === tab} aria-controls="geo-panel" tabIndex={t.id === tab ? 0 : -1} onClick={() => show(t.id)}
            className={'ease h-[40px] px-[6px] -mx-[6px] border-0 border-b-2 bg-transparent text-[13px] whitespace-nowrap tabular-nums ' + (t.id === tab ? 'border-accent text-text' : 'border-transparent text-muted hover:text-text')}
          >
            {t.name}{t.count !== null && <span className="text-subtle"> {t.count}</span>}
          </button>
        ))}
      </div>
      <div ref={body} role="tabpanel" id="geo-panel" aria-labelledby={'geo-tab-' + tab} className={BODY}>
        {tab === 'findings' && run?.shown && <Steps run={run} />}
        {research?.note && <p className={SIDE + ' py-[12px] border-b border-line-soft flex gap-[8px] text-[13px] leading-[20px] text-text-2'}><Warn size={14} className="flex-none mt-[3px] text-warn" /><span className="min-w-0 [overflow-wrap:anywhere]">{research.note}</span></p>}
        {tab === 'findings' ? <Findings report={report} site={site} />
          : !research ? <p className={SIDE + ' py-[20px] text-[13px] leading-[20px] text-muted'}>{later}</p>
          : tab === 'competitors' ? <Competitors r={research} site={site} /> : <Questions r={research} site={site} />}
      </div>
      {report.canFix && (tab === 'findings' || report.picked.length > 0) && <Foot report={report} />}
    </>
  );
}

/** Sends what is ticked to the agent. While it can't, it says why. */
function Foot({ report }: { report: GeoReport }) {
  const { picked, hold } = report;
  const off = !picked.length || !!hold;
  return (
    <div className="relative flex-none p-[12px] @min-[540px]/dock:px-[20px] border-t border-line-soft bg-bg flex flex-wrap items-center gap-x-[16px] gap-y-[8px]">
      <p id="geo-note" className="flex-1 min-w-[150px] text-[13px] leading-[20px] text-muted">{report.note}</p>
      <span className="flex items-center gap-[8px]">
        {hold?.agent && <button onClick={() => ui.openPanel('agent')} className={QUIET}>Set up</button>}
        <button
          // Not `disabled`: the browser would drop the focus on the press that starts the work.
          onClick={() => { if (!off) api?.fixFindings(picked, report.request); }} aria-disabled={off} aria-describedby="geo-note"
          className="ease h-[32px] px-[12px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold whitespace-nowrap tabular-nums aria-disabled:opacity-50 aria-disabled:cursor-default"
        >
          {picked.length ? 'Fix ' + picked.length + ' selected' : 'Fix selected'}
        </button>
      </span>
    </div>
  );
}
