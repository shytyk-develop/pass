'use client';
import { useEffect, useId, useState, type ReactNode } from 'react';
import { FAILED, useAction } from '@/lib/action';
import { api, ui, useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { geoView, type GeoReport, type GeoRow } from '@/lib/view/geo';
import { ActionButton } from '../ActionButton';
import { Fold } from '../Grow';
import { Check, Chevron, Spinner } from '../icons';
import { Swap } from '../Swap';
import { Empty } from './Empty';
import { Out, QUIET, Reveal } from './WindowParts';

const PROMISE = 'Makes the site easier to read and quote. It doesn’t guarantee a mention';
/** The same distance from the edges as in the head and the foot. */
const SIDE = 'px-[12px] @min-[540px]/dock:px-[20px]';

/** How AI search reads the live site. The head and the foot stay where they are, and only the list between them scrolls. */
export function GeoWindow() {
  const v = useView(geoView);
  const { report } = v;
  const stage = !v.geo ? 'asking' : report ? (report.canFix ? 'fix' : 'report') : v.running ? 'checking' : 'start';
  useEffect(() => {
    // The button that was pressed may be gone now. The window takes the focus, so that the keyboard goes on from here.
    if (document.activeElement === document.body) document.getElementById('dock-window')?.focus({ preventScroll: true });
  }, [stage]);
  return (
    <>
      <span role="status" className="sr-only">{report && !v.running ? report.title + (report.rows.length ? ', ' + report.rows.length + ' to look at' : '') : ''}</span>
      <Inside v={v} />
    </>
  );
}

function Inside({ v }: { v: ReturnType<typeof geoView> }) {
  const { status, error, start } = useAction();
  const check = () => void start(() => api?.checkGeo());
  const look = () => void start(async () => { await api?.askGeo(); if (useWorkspace.getState().geoError) throw FAILED; });
  // Reading the site takes longer than the answer to the press.
  const checking = v.running && status !== 'failed' ? 'busy' : status;
  const trouble = error || v.waits || (v.running ? '' : v.error);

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
        picture="geo" title="Can AI search read this site?"
        action={<><ActionButton status={checking} onClick={check} busy="Checking…" done="Started" failed="Not started">Check the site</ActionButton>{trouble && <p role="alert" className="text-center text-[#ff8589] [overflow-wrap:anywhere]">{trouble}</p>}</>}
        foot={<p className="text-center text-[13px] leading-[20px] text-subtle">{PROMISE}</p>}
      >
        Pass opens the live site the way a crawler does and makes 10 checks. No AI, no key, no cost
      </Empty>
    );
  }

  const { report } = v;
  if (report.closed !== null) {
    return (
      <Empty
        picture="geo" title={<Swap text={v.running ? 'Checking ' + v.host : 'The site didn’t open'} glow={v.running} />}
        action={<><ActionButton look="plain" status={checking} onClick={check} busy="Checking…" done="Checked" failed="Not checked">Check again</ActionButton>{trouble && <p role="alert" className="text-center text-[#ff8589] [overflow-wrap:anywhere]">{trouble}</p>}</>}
        foot={<p className="text-center text-[13px] leading-[20px] text-subtle">{PROMISE}</p>}
      >
        {report.closed && <span className="block">{report.closed}</span>}
        <span className="block text-subtle">{report.when}</span>
      </Empty>
    );
  }
  return (
    <div className="@container relative h-full flex flex-col">
      {report.clear && (
        <Empty picture="geo" title="Nothing to fix" below={<Rest report={report} />}>Search crawlers can open, read and quote this site</Empty>
      )}
      <div className="relative flex-none p-[12px] pr-[56px] @min-[540px]/dock:pl-[20px] border-b border-line-soft bg-bg flex flex-wrap items-start gap-x-[16px] gap-y-[8px]">
        <div className="flex-1 min-w-[150px]">
          <h2 className="text-[16px] leading-[24px] font-medium"><Swap text={report.title} /></h2>
          <p className="truncate text-[13px] leading-[20px] text-muted">{report.sub}</p>
        </div>
        <ActionButton size="s" look="plain" status={checking} onClick={check} busy="Checking…" done="Checked" failed="Not checked">Check again</ActionButton>
        {trouble && <p role="alert" className="basis-full text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">{trouble}</p>}
      </div>
      {!report.clear && (
        <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain">
          <ul className="m-0 p-0 list-none">
            {report.rows.map((r, i) => <li key={r.id}><Reveal i={i}><Finding r={r} /></Reveal></li>)}
          </ul>
          <Rest report={report} />
        </div>
      )}
      {report.canFix && <Foot report={report} />}
    </div>
  );
}

const LEVEL: Record<GeoRow['severity'], string> = { blocker: '#ff8589', important: 'var(--warn)', nice: 'var(--muted)' };

/** One problem: what and where. A press tells why it matters and what the result must be. */
function Finding({ r }: { r: GeoRow }) {
  const [open, setOpen] = useState(false);
  const body = useId();
  const { request } = r;
  return (
    <div className="border-b border-line-soft">
      <div className="group relative flex items-start pl-[4px] @min-[540px]/dock:pl-[12px] pr-[12px] @min-[540px]/dock:pr-[20px]">
        {/* The whole row opens. The tick and the button lie above it. */}
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={body} aria-label={r.level + ': ' + r.title} className="absolute inset-0 border-0 bg-transparent" />
        {r.canPick ? <Tick r={r} /> : (
          <span aria-hidden="true" className="w-[36px] flex-none pt-[13px] grid justify-center">
            {r.busy ? <Spinner size={14} /> : <span className="block w-[7px] h-[7px] mt-[4px] rounded-full" style={{ background: r.yours ? LEVEL[r.severity] : '#4a4a4a' }} />}
          </span>
        )}
        <span className="min-w-0 flex-1 py-[10px] px-[4px]">
          <span className="block text-[14px] leading-[20px] text-text [overflow-wrap:anywhere]">{r.title}</span>
          <span className="block text-[13px] leading-[20px] text-muted [overflow-wrap:anywhere]">
            <span style={{ color: LEVEL[r.severity] }}>{r.level}</span>{r.where && ' · ' + r.where}{r.yours && ' · Yours to do'}{r.state && <span className="text-text-2"> · {r.state}</span>}
          </span>
        </span>
        {request && (
          <button onClick={() => void api?.openRequest(request)} aria-label={'Show the request that fixes: ' + r.title} className={QUIET + ' relative flex-none self-center mx-[8px] !h-[28px] !px-[10px]'}>Show</button>
        )}
        <Chevron size={14} className={'flex-none mt-[14px] ml-[4px] text-subtle transition-transform duration-300 group-hover:text-text motion-reduce:transition-none ' + (open ? 'rotate-90' : '')} />
      </div>
      <div id={body}>
        <Fold open={open}>
          <dl className="m-0 pl-[44px] @min-[540px]/dock:pl-[52px] pr-[12px] @min-[540px]/dock:pr-[20px] pb-[16px] flex flex-col gap-[12px] text-[13px] leading-[20px]">
            <Said k="Why">{r.why}</Said>
            <Said k={r.yours ? 'What to do' : 'Fix'}>{r.fix}</Said>
            {r.places.length > 0 && (
              <Said k="Where">
                <ul className="m-0 p-0 list-none flex flex-col gap-[4px]">
                  {r.places.map((p, i) => (
                    <li key={i} className="[overflow-wrap:anywhere]">
                      {/^https?:\/\//.test(p.url) ? <Out href={p.url} whole>{p.at}</Out> : p.at}
                      {p.quote && <span className="mono block text-[12px] leading-[18px] text-muted">{p.quote}</span>}
                    </li>
                  ))}
                </ul>
              </Said>
            )}
          </dl>
        </Fold>
      </div>
    </div>
  );
}

const Said = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="max-w-[640px]">
    <dt className="text-subtle">{k}</dt>
    <dd className="m-0 text-text-2">{children}</dd>
  </div>
);

function Tick({ r }: { r: GeoRow }) {
  return (
    <label title={r.full ? 'Enough for one request' : undefined} className="relative w-[36px] flex-none pt-[11px] grid justify-center content-start cursor-pointer has-disabled:cursor-default">
      <input
        type="checkbox" checked={r.picked} disabled={r.full} onChange={(e) => ui.pickFinding(r.id, e.target.checked)} aria-label={'Fix: ' + r.title}
        className="ease peer col-start-1 row-start-1 appearance-none m-0 w-[18px] h-[18px] rounded-[5px] border border-[#5a5a5a] bg-transparent checked:bg-accent checked:border-accent disabled:opacity-40 cursor-[inherit] outline-none focus-visible:shadow-[0_0_0_2px_var(--bg),0_0_0_4px_var(--text)]"
      />
      <Check size={12} sw={3} className="col-start-1 row-start-1 m-[3px] text-on-accent opacity-0 peer-checked:opacity-100 pointer-events-none" />
    </label>
  );
}

const Head = ({ children }: { children: ReactNode }) => <h3 className="text-[13px] leading-[20px] font-medium text-text">{children}</h3>;

/** What is not to be fixed: checks that could not be made, those that have passed, and what only the owner can decide. */
function Rest({ report }: { report: GeoReport }) {
  return (
    <div className={(report.clear ? '' : SIDE + ' ') + 'py-[20px] flex flex-col gap-[24px] text-[13px] leading-[20px] text-muted'}>
      {report.unknown.length > 0 && (
        <section>
          <Head>Couldn’t check</Head>
          <ul className="m-0 mt-[4px] p-0 list-none flex flex-col gap-[4px]">
            {report.unknown.map((c) => <li key={c.key} className="[overflow-wrap:anywhere]"><span className="text-text-2">{c.name}</span>{c.note && <> · {c.note}</>}</li>)}
          </ul>
        </section>
      )}
      {report.passed.length > 0 && (
        <section>
          <Head>Passed</Head>
          <ul className="m-0 mt-[4px] p-0 list-none grid gap-x-[24px] gap-y-[4px] grid-cols-1 @min-[560px]:grid-cols-2">
            {report.passed.map((c) => (
              <li key={c.key} className="flex gap-[8px]"><Check size={13} sw={2.4} className="flex-none mt-[4px] text-ok" /><span className="min-w-0"><span className="text-text-2">{c.name}</span>{c.note && <> · {c.note}</>}</span></li>
            ))}
          </ul>
        </section>
      )}
      {report.bots.length > 0 && (
        <section>
          <Head>Up to you</Head>
          <p>These have no part in search, so Pass doesn’t grade them</p>
          <ul className="m-0 mt-[4px] p-0 list-none flex flex-col gap-[4px]">
            {report.bots.map((b) => <li key={b.name}><span className="text-text-2">{b.name}</span> · {b.allowed ? 'let in' : 'kept out'} · {b.use}</li>)}
          </ul>
        </section>
      )}
      <p className="text-subtle">{PROMISE}</p>
    </div>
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
