'use client';
import { useLayoutEffect, useRef, useState } from 'react';
import { useAction } from '@/lib/action';
import { MAX_NAME, MAX_NAMES, typed, type TypedName } from '@/lib/audit';
import { useScreen } from '@/lib/geo-screen';
import { api, useWorkspace } from '@/lib/store';
import { ActionButton } from '../../ActionButton';
import { Check, Plus, Trash } from '../../icons';
import { QUIET } from '../WindowParts';
import { FIELD } from './parts';

let last = 0;
const fresh = (text = ''): TypedName => ({ key: ++last, text });
/** There is always a line to write on. */
const linesOf = (names: string[]) => (names.length ? names : ['']).map(fresh);
const namesIn = (rows: TypedName[]) => rows.map((r) => r.text.trim()).filter(Boolean);
const same = (a: string[], b: string[]) => a.join('\n') === b.join('\n');

/**
 * What the site goes by. An agent suggests it, and only the owner can say that it is theirs: with a name that somebody else
 * has too, an AI answer would count that is not about them. So it has a button of its own, and saving the questions says nothing about it.
 */
export function Names({ site, names, confirmed }: { site: string; names: string[]; confirmed: boolean }) {
  const { status, error, start } = useAction();
  const [rows, setRows] = useState(() => typed.names.get(site) ?? linesOf(names));
  const type = (next: TypedName[]) => { typed.names.set(site, next); setRows(next); };
  const back = () => { typed.names.delete(site); setRows(linesOf(names)); };
  const given = namesIn(rows), changed = !same(given, names);
  const can = confirmed ? changed : given.length > 0;
  /** An error is about these, and not about what is typed after it. */
  const [sent, setSent] = useState<TypedName[]>();
  const confirm = () => {
    if (!can) return;
    setSent(rows);
    void start(async () => {
      await api?.confirmNames(given);
      return () => {
        if ((typed.names.get(site) ?? rows) !== rows) return; // more was typed in the meantime
        typed.names.delete(site);
        setRows(linesOf(useWorkspace.getState().geo?.names?.names ?? given));
      };
    });
  };
  // Confirmed in another tab, or suggested by an audit that has just ended.
  const [known, setKnown] = useState(names);
  if (known !== names) {
    setKnown(names);
    if (!same(known, names) && !typed.names.has(site)) setRows(linesOf(names));
  }
  // Whoever comes from an answer with a similar name goes on here.
  const first = useRef<HTMLInputElement>(null), add = useRef<HTMLButtonElement>(null);
  const wanted = useScreen((s) => s.goal === 'names');
  useLayoutEffect(() => { if (wanted) first.current?.focus({ preventScroll: true }); }, [wanted]);
  const [newest, setNewest] = useState(0);
  const more = () => { if (rows.length >= MAX_NAMES) return; const r = fresh(); setNewest(r.key); type([...rows, r]); };
  return (
    <form data-item="names" onSubmit={(e) => { e.preventDefault(); confirm(); }} className="flex flex-col gap-[12px] text-[13px] leading-[20px]">
      <div>
        <p className="mb-[4px] flex flex-wrap items-baseline justify-between gap-x-[16px]">
          <span className="text-[14px] font-medium text-text">Names</span>
          {confirmed && !changed ? <span className="flex items-center gap-[6px] text-muted"><Check size={12} sw={2.6} className="text-ok" />Confirmed</span> : <span className="text-warn">Not confirmed yet</span>}
        </p>
        <p className="text-muted">What people call you: the company, yourself or a product. Once you confirm them, an AI answer with one of these names counts as Named. Take full names: a word that others use too would count answers about them</p>
      </div>
      <ul className="m-0 p-0 list-none grid grid-cols-1 @min-[620px]/dock:grid-cols-2 gap-[8px]">
        {rows.map((r, i) => (
          <li key={r.key} className="flex items-center gap-[4px]">
            <input ref={i ? undefined : first} value={r.text} autoFocus={r.key === newest} maxLength={MAX_NAME} onChange={(e) => type(rows.map((x) => (x.key === r.key ? { ...x, text: e.target.value } : x)))} aria-label={'Name ' + (i + 1)} placeholder="At least 4 letters" autoComplete="off" className={FIELD} />
            <button type="button" onClick={() => { const rest = rows.filter((x) => x.key !== r.key); type(rest.length ? rest : linesOf([])); add.current?.focus(); }} aria-label={'Delete name ' + (i + 1)} className="ease flex-none w-[40px] h-[40px] grid place-items-center rounded-[8px] border-0 bg-transparent text-subtle hover:text-text"><Trash size={15} /></button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-[8px]">
        <button ref={add} type="button" onClick={more} aria-disabled={rows.length >= MAX_NAMES || undefined} className={QUIET + ' aria-disabled:opacity-50 aria-disabled:pointer-events-none'}><Plus size={13} />Add a name</button>
        <span className="text-subtle tabular-nums">{given.length} of {MAX_NAMES}</span>
        {(can || changed || status !== 'idle') && (
          <span className="ml-auto flex items-center gap-[8px]">
            {changed && <button type="button" onClick={back} className={QUIET}>Undo</button>}
            {(can || status !== 'idle') && <ActionButton type="submit" size="s" status={status} busy="Confirming…" done="Confirmed" failed="Not confirmed">{given.length ? 'Confirm names' : 'Confirm that there are none'}</ActionButton>}
          </span>
        )}
      </div>
      {can && <p className="text-subtle">The last AI answers are counted anew at once. This takes no credits</p>}
      {error && sent === rows && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </form>
  );
}
