'use client';
import { useEffect, useRef, useState } from 'react';
import { reason, useAction } from '@/lib/action';
import { ApiError, type ApiRestorePlan } from '@/lib/engine/client';
import type { Target } from '@/lib/engine/types';
import { api, engine, ui, useWorkspace } from '@/lib/store';
import { ActionButton } from '../ActionButton';
import { closeDialog } from '../dialog';
import { Spinner } from '../icons';
import { Out } from './WindowParts';

/** v4 · v4 and v5 · v4 to v7. They always follow one another. */
function span(versions: number[]) {
  const names = [...versions].sort((a, b) => a - b).map((v) => 'v' + v);
  return names.length > 2 ? names[0] + ' to ' + names[names.length - 1] : names.join(' and ');
}

/** The demo knows its versions itself, and nobody else works on its site. */
function demoPlan({ v }: Target): ApiRestorePlan {
  const undoes = useWorkspace.getState().deployments.map((x) => x.v).filter((x) => x > v);
  return { name: v ? 'v' + v : 'before Pass', head: '', undoes, not_built: [], commits: [], more_commits: 0, complete: true };
}

/** Asks before the site goes back to a version, and says what that undoes. */
export function RestoreDialog({ target }: { target: Target }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [plan, setPlan] = useState<ApiRestorePlan | null>(() => (api ? null : demoPlan(target)));
  /** Why it can't be done, or not now. */
  const [refused, setRefused] = useState('');
  /** The site was changed while this window was open. */
  const [again, setAgain] = useState(false);
  const { status, error, start } = useAction({ closes: true });
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal(); }, []);

  const { id } = target;
  useEffect(() => {
    let here = true;
    api?.planRestore(id).then((p) => { if (here) setPlan(p); }, (err) => { if (here) setRefused(reason(err)); });
    return () => { here = false; };
  }, [id]);

  const close = () => void closeDialog(dialog.current);
  const goBack = () => void start(async () => {
    if (!plan) return;
    if (!api) return () => engine.rollback(target.v);
    try {
      return await api.startRestore(id, plan.head);
    } catch (err) {
      if (!(err instanceof ApiError) || err.code !== 'moved') throw err;
      setPlan(await api.planRestore(id));
      setAgain(true);
      throw new Error('Nothing was changed yet. Look at the list once more.');
    }
  }, (ok) => { if (ok) close(); });

  const name = target.v ? 'v' + target.v : 'the site before Pass';
  const undoes = plan && plan.undoes.length > 0 && span(plan.undoes);
  return (
    <dialog
      ref={dialog} aria-labelledby="go-back" onClose={() => ui.setTarget(null)}
      onCancel={(e) => { e.preventDefault(); close(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}
      className="m-auto p-0 w-[460px] max-w-[calc(100vw-40px)] rounded-[16px] border border-line bg-surface text-text font-sans text-[14px] leading-[21px] backdrop:bg-black/60"
    >
      <div className="p-[20px] flex flex-col gap-[12px]">
        <h2 id="go-back" className="text-[16px] font-medium">Go back to {name}?</h2>
        {!plan && !refused && <p className="min-h-[42px] flex items-center gap-[10px] text-muted"><Spinner />Looking at what this undoes…</p>}
        {refused && <p role="alert" className="rise text-text-2 [overflow-wrap:anywhere]">{refused.replace(/\.?$/, '.')}</p>}
        {plan && (
          <div className="rise flex flex-col gap-[12px]">
            {again && <p role="alert" className="text-[13px] text-[#f5c46b]">The site has changed in the meantime. This is what going back undoes now:</p>}
            {undoes && <p className="text-text-2">This undoes {undoes}. You can return to {plan.undoes.length > 1 ? 'them' : 'it'} any time.</p>}
            {plan.not_built.map((text, i) => (
              <p key={i} className="text-text-2 [overflow-wrap:anywhere]">This takes out a change that did not finish going live: “{text}”.</p>
            ))}
            {plan.commits.length > 0 && (
              <div className="flex flex-col gap-[8px]">
                <p className="text-text-2">These changes were not made in Pass. They are undone too, and stay only in the history on GitHub:</p>
                <ul className="m-0 p-0 list-none max-h-[180px] overflow-y-auto rounded-[10px] border border-line-soft">
                  {plan.commits.map((c) => (
                    <li key={c.sha} className="min-h-[40px] py-[8px] px-[12px] border-t first:border-t-0 border-line-soft flex items-center gap-[10px] text-[13px]">
                      <span className="min-w-0 flex-1"><Out href={c.url}>{c.title || c.sha.slice(0, 7)}</Out></span>
                      {c.author && <span className="flex-none max-w-[130px] truncate text-muted">{c.author}</span>}
                    </li>
                  ))}
                </ul>
                {plan.more_commits > 0 && <p className="text-[13px] text-muted">and {plan.more_commits} more</p>}
              </div>
            )}
            {!plan.complete && <p className="text-[#f5c46b]">Changes made outside of Pass may be undone too. Pass can’t list them: the history on GitHub is too long or was rewritten.</p>}
            <p className="text-[13px] text-muted">Only the files of the site go back. A database and the settings of the hosting stay as they are.</p>
          </div>
        )}
        {error && <p role="alert" className="rise text-[13px] text-danger">{error}</p>}
        <div className="mt-[4px] flex justify-end gap-[8px]">
          <button autoFocus onClick={close} disabled={status === 'done'} data-look="plain" className="act h-[36px] px-[14px] rounded-[8px] border border-line bg-transparent text-[13px]">{refused ? 'Close' : 'Cancel'}</button>
          {!refused && <ActionButton status={status} onClick={goBack} disabled={!plan} busy="Going back…" done="Started" failed="Not started">Go back</ActionButton>}
        </div>
      </div>
    </dialog>
  );
}
