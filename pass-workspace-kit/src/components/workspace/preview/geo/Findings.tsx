'use client';
import { useId, useState } from 'react';
import { useAction } from '@/lib/action';
import { typed } from '@/lib/audit';
import { api, ui } from '@/lib/store';
import type { GeoReport, GeoRow } from '@/lib/view/geo';
import { ActionButton } from '../../ActionButton';
import { Fold } from '../../Grow';
import { Check, Chevron, Spinner, Warn } from '../../icons';
import { Out, QUIET, Reveal } from '../WindowParts';
import { FIELD, Files, Head, HONEST, Said, SIDE, Source } from './parts';

const LEVEL: Record<GeoRow['severity'], string> = { blocker: '#ff8589', important: 'var(--warn)', nice: 'var(--muted)' };

/** What the audit has found in the code, then what the checks have found on the live site. */
export function Findings({ report, site }: { report: GeoReport; site: string }) {
  const { review } = report;
  return (
    <>
      {report.warning && (
        <p className={SIDE + ' py-[12px] border-b border-line-soft flex gap-[8px] text-[13px] leading-[20px] text-text-2'}>
          <Warn size={14} className="flex-none mt-[3px] text-warn" /><span className="min-w-0">{report.warning}. So there are no findings about its code. Connect the right repository, or correct the address of the site</span>
        </p>
      )}
      {review && (
        <section>
          <div className={SIDE + ' pt-[16px] pb-[12px] border-b border-line-soft text-[13px] leading-[20px]'}>
            <p className="max-w-[720px] text-[14px] text-text-2 [overflow-wrap:anywhere]">{review.summary}</p>
            <p className="mt-[4px] text-subtle">{review.when}{review.leftOut > 0 && <> · {review.leftOut} left out: {review.leftOut === 1 ? 'it' : 'they'} didn’t check out</>}</p>
          </div>
          {review.rows.length > 0 ? <Rows rows={review.rows} /> : <p className={SIDE + ' py-[12px] border-b border-line-soft text-[13px] leading-[20px] text-muted'}>Nothing to fix in the code</p>}
        </section>
      )}
      {report.rows.length > 0 && (
        <section>
          {report.audited && <div className={SIDE + ' pt-[20px] pb-[8px] border-b border-line-soft text-[13px] leading-[20px]'}><Head>On the live site</Head><p className="text-subtle">{report.when}</p></div>}
          <Rows rows={report.rows} />
        </section>
      )}
      <Rest report={report} site={site} />
    </>
  );
}

const Rows = ({ rows }: { rows: GeoRow[] }) => (
  <ul className="m-0 p-0 list-none">
    {rows.map((r, i) => <li key={r.id}><Reveal i={i}><Finding r={r} /></Reveal></li>)}
  </ul>
);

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
            {r.busy ? <Spinner size={14} /> : <span className="block w-[7px] h-[7px] mt-[4px] rounded-full" style={{ background: r.yours || r.needs ? LEVEL[r.severity] : '#4a4a4a' }} />}
          </span>
        )}
        <span className="min-w-0 flex-1 py-[10px] px-[4px]">
          <span className="block text-[14px] leading-[20px] text-text [overflow-wrap:anywhere]">{r.title}</span>
          <span className="block text-[13px] leading-[20px] text-muted [overflow-wrap:anywhere]">
            <span style={{ color: LEVEL[r.severity] }}>{r.level}</span>{r.where && ' · ' + r.where}{r.yours && ' · Yours to do'}
            {r.needs && <span className="text-text-2"> · Needs your answer</span>}{r.state && <span className="text-text-2"> · {r.state}</span>}
          </span>
        </span>
        {request && (
          <button onClick={() => void api?.openRequest(request)} aria-label={'Show the request that fixes: ' + r.title} className={QUIET + ' relative flex-none self-center mx-[8px] !h-[28px] !px-[10px]'}>Show</button>
        )}
        <Chevron size={14} className={'flex-none mt-[14px] ml-[4px] text-subtle transition-transform duration-300 group-hover:text-text motion-reduce:transition-none ' + (open ? 'rotate-90' : '')} />
      </div>
      <div id={body}>
        <Fold open={open}>
          <div className="pl-[44px] @min-[540px]/dock:pl-[52px] pr-[12px] @min-[540px]/dock:pr-[20px] pb-[16px] flex flex-col gap-[12px] text-[13px] leading-[20px]">
            <dl className="m-0 flex flex-col gap-[12px]">
              <Said k="Why">{r.why}</Said>
              <Said k={r.yours ? 'What to do' : 'Fix'}>{r.fix}</Said>
              {r.places.length > 0 && (
                <Said k="Where">
                  <ul className="m-0 p-0 list-none flex flex-col gap-[4px]">
                    {r.places.map((p, i) => (
                      <li key={i} className="[overflow-wrap:anywhere]">
                        {p.url && /^https?:\/\//.test(p.url) ? <Out href={p.url} whole>{p.at}</Out> : p.at}{!p.url && ' · not there yet'}
                        {p.quote && <span className="mono block text-[12px] leading-[18px] text-muted">{p.quote}</span>}
                      </li>
                    ))}
                  </ul>
                </Said>
              )}
              {r.sources.length > 0 && (
                <Said k="Seen elsewhere">
                  <ul className="m-0 p-0 list-none flex flex-col gap-[4px]">
                    {r.sources.map((x, i) => <li key={i} className="[overflow-wrap:anywhere]"><Source url={x.url} /> <span className="block text-muted">{x.note}</span></li>)}
                  </ul>
                </Said>
              )}
            </dl>
            {r.ask.length > 0 && <Answers key={r.ask.join('\n')} r={r} />}
          </div>
        </Fold>
      </div>
    </div>
  );
}

/** What an agent cannot know. It fixes the problem once it does: nothing is made up. */
function Answers({ r }: { r: GeoRow }) {
  const { status, error, start } = useAction();
  const kept = r.id + '\n' + r.ask.join('\n'); // other questions want other answers
  const [answers, setAnswers] = useState(() => r.ask.map((_, i) => typed.answers.get(kept)?.[i] ?? r.answers[i] ?? ''));
  const type = (next: string[]) => { typed.answers.set(kept, next); setAnswers(next); };
  const same = answers.every((a, i) => a.trim() === (r.answers[i] ?? ''));
  const empty = !answers.some((a) => a.trim());
  return (
    <form
      className="max-w-[640px] flex flex-col gap-[12px]"
      onSubmit={(e) => { e.preventDefault(); if (!same && !empty) void start(() => api?.answerFinding(r.id, answers.map((a) => a.trim())).then(() => { typed.answers.delete(kept); })); }}
    >
      <p className="text-subtle">Only you know this. What you leave empty, the agent leaves out</p>
      {r.ask.map((question, i) => (
        <label key={i} className="flex flex-col gap-[6px]">
          <span className="text-text-2 [overflow-wrap:anywhere]">{question}</span>
          <input value={answers[i]} maxLength={500} onChange={(e) => type(answers.map((a, j) => (j === i ? e.target.value : a)))} className={FIELD} autoComplete="off" />
        </label>
      ))}
      <div className="flex flex-wrap items-center gap-[12px]">
        <ActionButton type="submit" size="s" look="plain" status={status} disabled={status === 'idle' && (same || empty)} busy="Saving…" done="Saved" failed="Not saved">Save answers</ActionButton>
        {error && <p role="alert" className="text-[#ff8589] [overflow-wrap:anywhere]">{error}</p>}
      </div>
    </form>
  );
}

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

/** What is not to be fixed: what the site says about itself, checks that could not be made or have passed, and what only the owner can decide. */
export function Rest({ report, site }: { report: GeoReport; site: string }) {
  return (
    <div className={(report.clear && !report.audited ? '' : SIDE + ' ') + 'py-[20px] flex flex-col gap-[24px] text-[13px] leading-[20px] text-muted'}>
      {report.review && (
        <section>
          <Head>What the site says about itself</Head>
          <dl className="m-0 mt-[4px] flex flex-col gap-[4px]">
            {report.review.told.map((x) => (
              <div key={x.key} className="flex flex-wrap gap-x-[8px]"><dt className="w-[96px] flex-none">{x.name}</dt><dd className="m-0 flex-1 min-w-[180px] [overflow-wrap:anywhere]">{x.text ? <span className="text-text-2">{x.text}</span> : <span className="text-warn">It doesn’t say</span>}</dd></div>
            ))}
          </dl>
        </section>
      )}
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
      {report.some && <Files site={site} />}
      <p className="text-subtle">{HONEST}</p>
    </div>
  );
}
