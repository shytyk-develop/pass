'use client';
import { useEffect, useState, type ReactNode } from 'react';
import { reason, useAction } from '@/lib/action';
import { countryName, CREDITS } from '@/lib/audit';
import type { ApiCell, ApiCellText, ApiGeo } from '@/lib/engine/client';
import { day, hm, plural } from '@/lib/format';
import { screen, useScreen } from '@/lib/geo-screen';
import { api, useWorkspace } from '@/lib/store';
import { came, CITES, SAID, saidOf, SHORT, textOf, type AnswersVM, type Tone } from '@/lib/view/answers';
import { ActionButton } from '../../ActionButton';
import { Fold } from '../../Fold';
import { Bang, Check, Spinner, Warn } from '../../icons';
import { QUIET } from '../WindowParts';
import { CitedSites, lineOf } from './CitedSites';
import { OlostepKey } from './Olostep';
import { INDENT, Source, TEXT_BUTTON } from './parts';
import { Fit } from './Reveal';

const COLOR: Record<Tone, string> = { good: 'text-ok', plain: 'text-text', quiet: 'text-muted', bad: 'text-warn', wait: 'text-subtle' };
const dash = <span className="block w-[8px] h-[1.5px] mx-[2px] rounded-full bg-[#5a5a5a]" />;
const SIGN: Record<Tone, ReactNode> = { good: <Check size={12} sw={2.6} />, plain: <span className="block w-[6px] h-[6px] mx-[3px] rounded-full bg-text" />, quiet: dash, bad: <Bang size={12} />, wait: <Spinner size={12} /> };
/** In a very narrow window the price must not be cut off. */
const WRAP = ' !h-auto min-h-[32px] py-[6px] !whitespace-normal text-left';
const COLUMNS = '@min-[620px]/dock:grid-cols-[minmax(0,1fr)_repeat(3,128px)]';

/** The answers word for word, with their sources. They are long, so they come only once somebody opens one, or a site that they cite. */
function useTexts(version: string, wanted: boolean) {
  const [got, setGot] = useState<{ version: string; cells: ApiCellText[] | null; error: string }>({ version: '', cells: null, error: '' });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (!wanted) return;
    let gone = false;
    void api?.getAnswers().then((cells) => { if (!gone) setGot({ version, cells, error: '' }); }, (err) => { if (!gone) setGot((g) => ({ ...g, version, error: reason(err) })); });
    return () => { gone = true; };
  }, [version, wanted, turn]);
  return { cells: got.cells, error: got.version === version ? got.error : '', again: () => { setGot((g) => ({ ...g, error: '' })); setTurn((n) => n + 1); } };
}

export type Texts = ReturnType<typeof useTexts>;

/** What AI assistants answer to the questions of the customers: a line for each question, a column for each assistant. */
export function Answers({ v, olostep, now }: { v: AnswersVM; olostep: ApiGeo['olostep']; now: number }) {
  const item = useScreen((s) => s.item);
  const open = v.questions.flatMap((q) => q.cells).find((c) => keyOf(c) === item);
  const texts = useTexts(v.version, !!open || !!item?.startsWith(CITES));
  const { last } = v;
  if (!last && !v.ready) return <div className={INDENT}><OlostepKey olostep={olostep}>See whether Google AI Overview, Google AI Mode and ChatGPT name you. This needs a key of Olostep.</OlostepKey></div>;
  return (
    <div className={INDENT + ' flex flex-col gap-[20px] text-[13px] leading-[20px]'}>
      <Top v={v} />
      {last && (
        <div>
          <div aria-hidden="true" className={'hidden @min-[620px]/dock:grid pb-[8px] text-subtle ' + COLUMNS}>
            <span />{last.engines.map((e) => <span key={e.id} className="px-[8px] truncate" title={e.name}>{SHORT[e.id] ?? e.name}</span>)}
          </div>
          <ul className="m-0 p-0 list-none">
            {v.questions.map((q) => (
              <li key={q.id} data-item={lineOf(q.id)} className={'border-t border-line-soft' + (q.byName ? ' mt-[16px]' : '')}>
                {q.byName && <p className="pt-[12px] text-subtle"><span className="text-text-2">Found by name</span>, not in the number above</p>}
                <div className={'grid grid-cols-1 @min-[420px]/dock:grid-cols-3 @min-[620px]/dock:items-center gap-y-[4px] py-[10px] ' + COLUMNS}>
                  <p className="col-span-full @min-[620px]/dock:col-span-1 @min-[620px]/dock:pr-[16px] text-[14px] leading-[20px] text-text [overflow-wrap:anywhere] flex">{q.number && <span className="flex-none w-[24px] text-subtle tabular-nums">{q.number}</span>}<span className="min-w-0">{q.text}</span></p>
                  {q.cells.map((c) => <Cell key={c.engine} c={c} going={v.going} question={q.text} name={last.engines.find((e) => e.id === c.engine)?.name ?? c.engine} open={open === c} />)}
                </div>
                <Fold open={!!open && open.question === q.id} lazy>{open && open.question === q.id ? <Said c={open} v={v} now={now} texts={texts} /> : null}</Fold>
              </li>
            ))}
          </ul>
        </div>
      )}
      <CitedSites v={v} texts={texts} />
      {!last ? null : (
        <div className="flex flex-col gap-[8px] text-muted">
          {v.compared && <p className="text-text-2"><span className="block">{v.compared.then}</span><span className="block">{v.compared.now}</span><span className="text-muted">{v.compared.changed}</span></p>}
          {v.unsure && <p>{v.unsure}</p>}
          {v.troubles.map((t) => <p key={t.name} className="[overflow-wrap:anywhere]"><span className="text-text-2">{t.name}:</span> {t.why}</p>)}
          <p>{v.spent}. Asked on {day(Date.parse(last.asked_at), now)} at {hm(Date.parse(last.asked_at))} for {countryName(last.country)}{last.run_url && <>. <Source url={last.run_url}>Run on GitHub</Source></>}</p>
        </div>
      )}
      {!v.ready && <OlostepKey olostep={olostep}>To ask again, Pass needs a key of Olostep that works.</OlostepKey>}
    </div>
  );
}

/** Once nobody works on it, nothing is on its way either. */
const labelOf = (c: ApiCell, going: boolean): [string, Tone] => (c.status === 'waiting' && !going ? ['Not read yet', 'quiet'] : saidOf(c));
const quoted = (names: string[]) => names.map((n) => '“' + n + '”').join(' or ');
const keyOf = (c: ApiCell) => 'answer ' + c.question + ' ' + c.engine;

/** The number, what goes on, and the way to ask again. */
function Top({ v }: { v: AnswersVM }) {
  const ask = useAction(), stop = useAction();
  const [asking, setAsking] = useState(false);
  const { last } = v;
  const agent = useWorkspace((s) => s.agent);
  // The button that was pressed gives way to another one. The keyboard goes on from the row.
  useEffect(() => { if (document.activeElement === document.body) document.querySelector<HTMLElement>('[data-row="answers"] h3 button')?.focus({ preventScroll: true }); }, [v.going]);
  const why = v.hold || (v.price ? '' : 'There are no questions for these customers. A full audit writes them, or write your own in the row Questions');
  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-x-[16px] gap-y-[12px]">
        <div className="min-w-0 max-w-[420px]">
          <p className="text-[18px] leading-[26px] font-medium text-text tabular-nums">{v.total || 'Nobody has been asked yet'}</p>
          {v.more && <p className="text-muted">{v.more}</p>}
          {v.byName && <p className="text-muted">{v.byName}</p>}
        </div>
        {v.going ? <ActionButton size="s" look="plain" status={last?.stopping && stop.status !== 'failed' ? 'busy' : stop.status} onClick={() => void stop.start(() => api?.stopAnswers())} busy="Stopping…" done="Stopping" failed="Not stopped">Stop</ActionButton>
          : v.ready && <button onClick={() => setAsking(!asking)} aria-expanded={asking} className={QUIET + WRAP}>{last ? 'Check AI answers again' : 'Check AI answers'}</button>}
      </div>
      {(v.news || stop.error) && <p role={stop.error ? 'alert' : undefined} className={'mt-[8px] max-w-[600px] ' + (stop.error ? 'text-warn' : 'text-text-2')}>{stop.error || v.news}</p>}
      <p className="mt-[8px] max-w-[600px] text-subtle">AI answers change by themselves. One measurement proves nothing, good or bad</p>
      <Fold open={asking && !v.going && v.ready} lazy>
        <div className="mt-[12px] p-[16px] rounded-[12px] bg-surface flex flex-col items-start gap-[12px]">
          {why ? <p className="text-muted">{why}</p> : (
            <>
              <p className="text-text-2">{plural(v.count, 'question')} to {CREDITS.assistants} assistants. This takes up to <span className="text-text font-medium">{v.price} credits</span> at Olostep, {CREDITS.answer} for each answer</p>
              {agent?.public && <p className="text-muted">The repository is public: anyone can read these questions in the log on GitHub</p>}
              <span className="flex flex-wrap gap-[8px]">
                <ActionButton size="s" className={WRAP} status={ask.status} onClick={() => void ask.start(() => api?.checkAnswers(v.price), (ok) => { if (ok) setAsking(false); })} busy="Starting…" done="Started" failed="Not started">Ask for up to {v.price} credits</ActionButton>
                <button onClick={() => setAsking(false)} className={QUIET}>Cancel</button>
              </span>
            </>
          )}
          {ask.error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{ask.error}</p>}
        </div>
      </Fold>
    </div>
  );
}

/** One assistant and one question. In a narrow window it says itself which assistant. */
function Cell({ c, going, question, name, open }: { c: ApiCell; going: boolean; question: string; name: string; open: boolean }) {
  const [said, tone] = labelOf(c, going);
  const was = c.before && c.before.status !== c.status && ['good', 'plain', 'quiet'].includes(tone) && c.status !== 'stopped' ? SAID[c.before.status][0] : '';
  const can = c.status !== 'waiting' || !going;
  /** What there is to know about it at a glance. */
  const [note, color] = c.names?.length ? ['as ' + c.names.join(' or '), 'text-muted'] : c.unsure ? ['not certain', 'text-warn'] : c.similar ? ['similar name', 'text-warn'] : [];
  return (
    <button
      onClick={() => { if (can) screen.toggleItem('answers', keyOf(c), open); }} aria-expanded={can ? open : undefined} aria-disabled={!can || undefined} aria-label={question + ' ' + name + ': ' + said + (note ? ', ' + note : '') + (was ? ', before that ' + was : '')}
      className="geo-column min-h-[40px] min-w-0 -mx-[8px] @min-[420px]/dock:mx-0 flex items-baseline @min-[420px]/dock:block px-[8px] py-[6px] rounded-[8px] border-0 text-left text-[13px] leading-[18px] aria-expanded:bg-surface-2 aria-disabled:cursor-default"
    >
      <span className="flex-none w-[84px] @min-[420px]/dock:w-auto block @min-[620px]/dock:hidden text-[12px] text-subtle truncate">{SHORT[c.engine] ?? name}</span>
      <span className="block min-w-0">
      <span className={'flex items-center gap-[6px] ' + COLOR[tone]}><span aria-hidden="true" className="flex-none w-[12px] flex justify-center">{SIGN[tone]}</span><span className="min-w-0">{said}</span></span>
      {note && <span className={'block pl-[18px] text-[12px] [overflow-wrap:anywhere] ' + color}>{note}</span>}
      {was && <span className="block pl-[18px] text-[12px] text-subtle">was {was}</span>}
      </span>
    </button>
  );
}

const Doubt = ({ children }: { children: ReactNode }) => <p className="mt-[8px] flex gap-[8px] text-warn"><Warn size={14} className="flex-none mt-[3px]" /><span>{children}</span></p>;

/** What this assistant has said, with its sources. A stranger's words: plain text, and only http leads anywhere. */
function Said({ c, v, now, texts }: { c: ApiCell; v: AnswersVM; now: number; texts: Texts }) {
  const engine = v.last?.engines.find((e) => e.id === c.engine);
  const whole = textOf(c, texts.cells);
  const at = c.asked_at && Date.parse(c.asked_at);
  const more = (whole?.more_sources ?? 0) + (whole?.hidden ?? 0);
  return (
    <div className="mb-[14px] p-[16px] @min-[520px]/dock:p-[20px] rounded-[12px] bg-surface">
      <p className="text-text font-medium">{engine?.name}: {labelOf(c, v.going)[0]}</p>
      <p className="text-subtle">{[at ? day(at, now) + ' at ' + hm(at) : '', v.last ? countryName(v.last.country) : ''].filter(Boolean).join(', ')}</p>
      {c.before && <p className="text-muted">On {day(Date.parse(c.before.at), now)}: {SAID[c.before.status][0]}</p>}
      {c.status === 'not_shown' && <p className="mt-[8px] text-muted">Google shows no AI Overview for this question. It isn’t counted</p>}
      {c.why && <p className="mt-[8px] text-text-2 [overflow-wrap:anywhere]">{c.why}</p>}
      {!!c.names?.length && <p className="mt-[8px] text-text-2">It names you as {quoted(c.names)}{c.below && '. That is further down than the part of the answer that Pass keeps'}</p>}
      {c.repeats && <p className="mt-[8px] text-text-2">The question already has your {c.repeats}. Read the answer to see whether it knows you</p>}
      {c.unsure && <Doubt>Not certain. Pass keeps the first part of this answer, and it was cut before your names were confirmed. The next check reads it whole</Doubt>}
      {c.similar && (v.last?.names?.length ? <Doubt>A source without an address has your name or a similar one. Only the text of the answer counts</Doubt> : (
        <Doubt>A similar name is in the answer. Check whether it is you. It isn’t counted{v.suggested && <button onClick={screen.names} className={TEXT_BUTTON + ' block mt-[4px]'}>Confirm your names</button>}</Doubt>
      ))}
      {c.in_sources && c.status !== 'cited' && <p className="mt-[8px] text-text-2">Your site is among the pages it looked at, but the answer doesn’t cite it</p>}
      {came(c) && (
        <Fit what={(whole ? 'text' : texts.error) + keyOf(c)} className="mt-[12px]">
          {texts.error ? <p role="alert" className="text-warn">{texts.error} <button onClick={texts.again} className={TEXT_BUTTON + ' ml-[6px]'}>Try again</button></p>
            : !whole ? <p className="flex items-center gap-[8px] text-muted"><Spinner size={13} />Getting the answer</p> : (
              <>
                <p className="max-w-[640px] whitespace-pre-wrap text-[14px] leading-[22px] text-text-2 [overflow-wrap:anywhere]">{whole.text}{whole.cut && ' …'}</p>
                {whole.sources.length > 0 && (
                  <ul className="m-0 mt-[16px] p-0 list-none flex flex-col gap-[6px]">
                    {whole.sources.map((s, i) => (
                      <li key={i} className="grid grid-cols-1 @min-[520px]/dock:grid-cols-[72px_minmax(0,1fr)] gap-x-[12px]">
                        <span className="text-subtle">{s.cited ? 'Cited' : 'Looked at'}</span>
                        <span className="min-w-0"><Source url={s.url} />{s.title && <span className="block text-muted [overflow-wrap:anywhere]">{s.title}</span>}</span>
                      </li>
                    ))}
                  </ul>
                )}
                {more > 0 && <p className="mt-[8px] text-subtle">{plural(more, 'more source')}</p>}
                {!whole.sources.length && !more && <p className="mt-[12px] text-subtle">{whole.searched === false ? 'It answered without looking on the web' : 'It names no sources'}</p>}
              </>
            )}
        </Fit>
      )}
    </div>
  );
}
