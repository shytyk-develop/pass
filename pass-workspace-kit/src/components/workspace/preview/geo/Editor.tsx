'use client';
import { useRef, useState } from 'react';
import { useAction } from '@/lib/action';
import { MAX_QUERY, MAX_QUESTION, MAX_QUESTIONS, typed, type Typed } from '@/lib/audit';
import type { ApiQuestion } from '@/lib/engine/client';
import { api, useWorkspace } from '@/lib/store';
import { ActionButton } from '../../ActionButton';
import { Plus, Trash } from '../../icons';
import { QUIET } from '../WindowParts';
import { FIELD } from './parts';

let last = 0;
const fresh = (q?: ApiQuestion): Typed => ({ key: ++last, id: q?.id, text: q?.text ?? '', query: q?.query ?? '' });
const same = (a: Typed[], b: ApiQuestion[]) => a.length === b.length && a.every((q, i) => q.id === b[i].id && q.text === b[i].text && q.query === b[i].query);

/** The questions as the owner wants them. What has been typed stays while the window is closed. */
export function Editor({ site, questions, hold }: { site: string; questions: ApiQuestion[]; /** Not now, and why. */ hold: string }) {
  const { status, error, start } = useAction();
  const [rows, setRows] = useState(() => typed.questions.get(site) ?? questions.map(fresh));
  const type = (next: Typed[]) => { typed.questions.set(site, next); setRows(next); };
  const change = (key: number, part: Partial<Typed>) => type(rows.map((q) => (q.key === key ? { ...q, ...part } : q)));
  const changed = !same(rows, questions);
  /** The one about the name is there for good, and is counted apart. The backend adds it where it is missing. */
  const isName = (q: Typed) => !!q.id && questions.some((x) => x.id === q.id && x.by_name);
  const name = rows.find(isName), own = rows.filter((q) => !isName(q));
  const most = MAX_QUESTIONS - 1;
  const back = () => { typed.questions.delete(site); setRows(questions.map(fresh)); };
  const save = () => {
    if (!changed || hold) return;
    const sent = rows.map(({ id, text, query }) => ({ id, text, query }));
    void start(async () => {
      await api?.saveQuestions(sent);
      // The backend has numbered them anew, so from now on these are the ones that are changed.
      return () => {
        if ((typed.questions.get(site) ?? rows) !== rows) return; // more was typed in the meantime
        typed.questions.delete(site);
        setRows((useWorkspace.getState().geo?.questions ?? []).map(fresh));
      };
    });
  };
  // Saved, here or in another tab: from now on that is what is changed.
  const [known, setKnown] = useState(questions);
  if (known !== questions) {
    const news = known.length !== questions.length || known.some((q, i) => q.id !== questions[i].id || q.text !== questions[i].text || q.query !== questions[i].query);
    setKnown(questions);
    if (news && !typed.questions.has(site)) setRows(questions.map(fresh));
  }
  const add = useRef<HTMLButtonElement>(null);
  /** The one that was just added: the keyboard goes on there. */
  const [newest, setNewest] = useState(0);
  const more = () => { const q = fresh(); setNewest(q.key); type([...rows, q]); };
  return (
    <form onSubmit={(e) => { e.preventDefault(); save(); }} className="flex flex-col gap-[16px] text-[13px] leading-[20px]">
      <p className="text-muted"><span className="block mb-[4px] text-[14px] font-medium text-text">Questions</span>The next audit and the next check of the AI answers use these. A question in other words begins a new comparison</p>
      <ol className="m-0 p-0 list-none flex flex-col gap-[16px]">
        {[...own, ...(name ? [name] : [])].map((q, i) => (
          <li key={q.key} className="flex items-start gap-[8px]">
            <span aria-hidden="true" className="hidden @min-[420px]/dock:block w-[18px] flex-none pt-[10px] text-subtle tabular-nums">{q !== name && i + 1}</span>
            <span className="flex-1 min-w-0">
              {q === name && <span className="block pb-[6px] text-muted">By name: do they know you?</span>}
              <span className="min-w-0 grid grid-cols-1 @min-[620px]/dock:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] gap-[8px]">
              <input value={q.text} autoFocus={q.key === newest} maxLength={MAX_QUESTION} onChange={(e) => change(q.key, { text: e.target.value })} aria-label={q === name ? 'Question by name' : 'Question ' + (i + 1)} placeholder="What would a customer ask?" autoComplete="off" className={FIELD} />
              <input value={q.query} maxLength={MAX_QUERY} onChange={(e) => change(q.key, { query: e.target.value })} aria-label={'Search in Google for ' + (q === name ? 'the question by name' : 'question ' + (i + 1))} placeholder="Short search, up to 5 words" autoComplete="off" className={FIELD} />
              </span>
            </span>
            {q === name ? <span className="flex-none w-[40px]" /> : <button type="button" onClick={() => { type(rows.filter((x) => x.key !== q.key)); add.current?.focus(); }} aria-label={'Delete question ' + (i + 1)} className="ease flex-none w-[40px] h-[40px] grid place-items-center rounded-[8px] border-0 bg-transparent text-subtle hover:text-text"><Trash size={15} /></button>}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-[8px]">
        <button ref={add} type="button" onClick={more} disabled={own.length >= most} className={QUIET + ' disabled:opacity-50'}><Plus size={13} />Add a question</button>
        <span className="text-subtle tabular-nums">{own.length} of {most}</span>
        {(changed || status !== 'idle') && (
          <span className="ml-auto flex items-center gap-[8px]">
            <button type="button" onClick={back} className={QUIET}>Undo</button>
            <ActionButton type="submit" size="s" status={status} disabled={!!hold && status === 'idle'} busy="Saving…" done="Saved" failed="Not saved">Save</ActionButton>
          </span>
        )}
      </div>
      {changed && hold && <p className="text-muted">{hold}</p>}
      {error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </form>
  );
}
