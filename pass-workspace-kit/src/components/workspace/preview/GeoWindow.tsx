'use client';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { FAILED, useAction } from '@/lib/action';
import { reportUrl } from '@/lib/engine/client';
import { bring } from '@/lib/fold';
import { place, screen, useScreen } from '@/lib/geo-screen';
import { api, ui, useWorkspace } from '@/lib/store';
import type { GeoReport, GeoView, SchemeVM } from '@/lib/view/geo';
import { useGeo } from '@/lib/view/use-geo';
import { ActionButton } from '../ActionButton';
import { Fold } from '../Fold';
import { Swap } from '../Swap';
import { Empty } from './Empty';
import { AuditForm } from './geo/AuditForm';
import { Flow } from './geo/Flow';
import { MAIN, SIDE, TEXT_BUTTON } from './geo/parts';
import { Scheme } from './geo/Scheme';
import { QUIET } from './WindowParts';

/** How AI search sees the site. The head and the foot stay where they are, and only what is between them scrolls. */
export function GeoWindow() {
  const v = useGeo();
  const { report, site } = v;
  // The form before an audit belongs to one site.
  const [asking, setAsking] = useState<string | null>(null);
  const form = asking !== null && asking === site && !!v.geo?.address;
  const stage = form ? 'form' : !v.geo ? 'asking' : report ? (report.busy ? 'busy' : 'report') : 'start';
  useEffect(() => {
    // The button that was pressed may be gone now. The window takes the focus, so that the keyboard goes on from here.
    if (document.activeElement === document.body) document.getElementById('dock-window')?.focus({ preventScroll: true });
  }, [stage]);
  return (
    <>
      <span aria-live="polite" className="sr-only">{report ? (report.active ? report.rows.find((r) => r.id === report.active)?.name : report.title) : ''}</span>
      {/* The AI assistants come one after the other, and apart from the audit. */}
      <span aria-live="polite" className="sr-only">{report?.answers?.last && !report.active ? 'AI answers: ' + report.answers.total + (report.answers.more ? '. ' + report.answers.more : '') : ''}</span>
      {form && v.geo ? <AuditForm key={site} site={site} geo={v.geo} closed={v.closed} done={() => setAsking(null)} /> : <Inside v={v} ask={() => setAsking(site)} />}
    </>
  );
}

const Alert = ({ children }: { children: string }) => <p role="alert" className="text-center text-[13px] leading-[20px] text-warn [overflow-wrap:anywhere]">{children}</p>;

/** `ask`: open the form that comes before an audit. */
function Inside({ v, ask }: { v: GeoView; ask: () => void }) {
  const { status, error, start } = useAction();
  const look = () => void start(async () => { await api?.askGeo(); if (useWorkspace.getState().geoError) throw FAILED; });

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
  if (!v.geo.address && !v.report) {
    return (
      <Empty picture="geo" title="This site has no address" action={<button onClick={() => ui.setAdding(true)} className={QUIET}>Add the address</button>}>
        Choose the site in the list and enter the address that visitors use
      </Empty>
    );
  }
  if (v.report) return <Report v={v} report={v.report} ask={ask} />;
  const trouble = error || v.waits || v.error || '';
  return (
    <div className="h-full flex flex-col">
      <Head title="GEO" sub="Not checked" />
      <div className={BODY}>
        <Scheme v={{ ...IDLE, sources: v.asks.map((id) => ({ id, name: '', state: 'idle' })) }} acts={[]} />
        <div className="px-[16px] pt-[24px] pb-[32px] flex flex-col items-center text-center">
          <h3 className="text-[24px] leading-[32px] font-medium text-balance">How does AI search see this site?</h3>
          <p className="mt-[8px] text-[14px] leading-[20px] text-muted text-balance">See who gets named instead of you and what your site leaves out</p>
          <div className="mt-[24px] flex flex-wrap justify-center items-center gap-[12px]">
            <button onClick={ask} className={MAIN}>Run full audit</button>
            <ActionButton look="ghost" className="!text-text" status={status} onClick={() => void start(() => api?.checkGeo())} busy="Checking…" done="Started" failed="Not started">Only check the site</ActionButton>
          </div>
          {trouble && <div className="mt-[16px]"><Alert>{trouble}</Alert></div>}
        </div>
      </div>
    </div>
  );
}

const BODY = 'flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain [overflow-anchor:none]';
/** Nobody has been asked yet, so the drawing has nothing to tell. */
const IDLE: SchemeVM = {
  idle: true, progress: 0, sources: [], at: null, label: '', tone: 'idle', named: [], own: 0, leaders: 0, rest: false, names: [], opens: false, questions: 0, question: null, pages: [], ofPages: 0, opening: false, asking: false, way: () => null,
};

/** `works`: a step without a text of its own goes on. `line`: how far it is, from 0 to 1; null when it is over. */
function Head({ title, sub, works = false, quick = false, line = null, children }: { title: string; sub: string; works?: boolean; quick?: boolean; line?: number | null; children?: ReactNode }) {
  return (
    <div className={'relative flex-none h-[76px] flex items-center gap-[16px] border-b border-line-soft bg-bg !pr-[64px] ' + SIDE}>
      <div className="flex-1 min-w-0">
        {/* Questions follow each other too fast for one title to fade into the next. */}
        <h2 title={title} className={'text-[20px] leading-[26px] font-medium truncate ' + (works ? 'text-subtle' : '')}>{quick ? title : <Swap text={title} glow={works} className="swap-line" />}</h2>
        <p className="text-[13px] leading-[18px] text-muted tabular-nums truncate">{sub}</p>
      </div>
      {children}
      <span aria-hidden="true" className="geo-line absolute inset-x-0 -bottom-px h-px bg-white" style={{ transform: `scaleX(${line ?? 1})`, opacity: line === null ? 0 : 1 }} />
    </div>
  );
}

/** It is still to be read while it goes away. */
function Trouble({ text }: { text: string }) {
  const [last, setLast] = useState(text);
  if (text && text !== last) setLast(text);
  return <div className={'py-[10px] border-b border-line-soft ' + SIDE}>{last && <Alert>{last}</Alert>}</div>;
}

function Report({ v, report, ask }: { v: GeoView; report: GeoReport; ask: () => void }) {
  const view = useRef<HTMLDivElement>(null);
  const goal = useScreen((s) => s.goal);
  const here = useRef(false);
  useLayoutEffect(() => {
    const box = view.current;
    if (!box) return;
    // When the window itself is just opening, all of it is there from the start, as it was left.
    if (!here.current) box.scrollTop = place.top;
    const to = goal && box.querySelector(`[data-item="${CSS.escape(goal)}"],[data-row="${CSS.escape(goal)}"]`);
    if (to) bring(to, !here.current);
    here.current = true;
    if (goal) screen.arrived();
  }, [goal]);
  // Each button has its own: one takes the place of the other.
  const check = useAction(), stop = useAction();
  const customers = v.geo?.customers;
  // The customers are known from the last time. They can be changed in the row with the questions.
  const again = () => {
    if (!report.audited) void check.start(() => api?.checkGeo());
    // With a key of Olostep it takes credits, so the person sees how many before it starts.
    else if (!customers?.known || v.closed || v.geo?.olostep.ready) ask();
    else void check.start(() => api?.startAudit({ country: customers.country, language: customers.language, market: customers.market, report_language: customers.report_language }, false));
  };
  const stopping = !!report.run?.stopping;
  const trouble = check.error || stop.error || v.waits || (report.busy ? '' : v.error) || '';
  return (
    <div className="h-full flex flex-col">
      <Head title={report.title} sub={report.sub} works={report.works} quick={report.busy && !report.works} line={report.busy ? Math.max(0.02, report.scheme.progress) : null}>
        {v.going ? <ActionButton key="stop" size="s" look="ghost" status={stopping && stop.status !== 'failed' ? 'busy' : stop.status} onClick={() => void stop.start(() => api?.stopAudit())} busy="Stopping…" done="Stopping" failed="Not stopped">Stop</ActionButton>
          : !report.busy && (
            <span className="flex-none flex items-center gap-[4px]">
              <ActionButton key="again" size="s" look="ghost" status={check.status} onClick={again} busy="Starting…" done="Started" failed="Not started">Check again</ActionButton>
              {!report.audited && <button onClick={ask} className={MAIN + ' !h-[32px] !px-[12px]'}>Run full audit</button>}
            </span>
          )}
      </Head>
      <Fold open={!!trouble} className="flex-none"><Trouble text={trouble} /></Fold>
      <div ref={view} onScroll={(e) => { place.top = e.currentTarget.scrollTop; }} className={BODY}>
        <Scheme v={report.scheme} acts={report.acts} />
        {v.geo && <Flow report={report} geo={v.geo} change={ask} />}
      </div>
      <Fold open={!report.busy} lazy className="flex-none"><Foot report={report} site={v.site ?? ''} /></Fold>
    </div>
  );
}

/** The report as a file, and what goes to the agent. While nothing can, it says why. */
function Foot({ report, site }: { report: GeoReport; site: string }) {
  const { picked, hold } = report;
  const off = !picked.length || !!hold;
  return (
    <div className={'relative flex-none min-h-[60px] py-[12px] border-t border-line-soft bg-bg flex flex-wrap items-center gap-x-[16px] gap-y-[8px] text-[13px] leading-[20px] ' + SIDE}>
      <span className="text-subtle hidden @min-[600px]/dock:block">Report</span>
      <a href={reportUrl(site, 'md')} download aria-label="Report as Markdown" className={TEXT_BUTTON}>Markdown</a>
      <a href={reportUrl(site, 'json')} download aria-label="Report as JSON" className={TEXT_BUTTON}>JSON</a>
      <span className="ml-auto flex flex-wrap justify-end items-center gap-x-[16px] gap-y-[8px]">
        <span id="geo-note" className="text-muted text-right">{report.note}</span>
        {hold?.agent && picked.length > 0 && <button onClick={() => ui.openPanel('agent')} className={TEXT_BUTTON}>Set up</button>}
        <button
          // Not `disabled`: the browser would drop the focus on the press that starts the work.
          onClick={() => { if (!off) api?.fixFindings(picked, report.request); }} aria-disabled={off} aria-describedby="geo-note" className={MAIN + ' tabular-nums'}
        >
          {picked.length && !hold ? 'Fix ' + picked.length + ' with the agent' : 'Fix with the agent'}
        </button>
      </span>
    </div>
  );
}
