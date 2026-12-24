import { useEffect, useRef } from 'react';
import { useAction } from '@/lib/action';
import type { ApiSite } from '@/lib/engine/client';
import { siteLabel } from '@/lib/site';
import { api, ui } from '@/lib/store';
import { ActionButton } from '../ActionButton';
import { closeDialog } from '../dialog';

/** Asks before a site and everything Pass keeps about it are deleted. */
export function RemoveSiteDialog({ site }: { site: ApiSite }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { status, error, start } = useAction({ closes: true });
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal(); }, []);

  const close = () => void closeDialog(dialog.current);
  const remove = () => void start(() => api?.removeSite(site.id), (ok) => { if (ok) close(); });

  return (
    <dialog
      ref={dialog} aria-labelledby="remove-site" onClose={() => ui.setRemoving(null)}
      onCancel={(e) => { e.preventDefault(); close(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}
      className="m-auto p-0 w-[420px] max-w-[calc(100vw-40px)] rounded-[16px] border border-line bg-surface text-text font-sans text-[14px] leading-[21px] backdrop:bg-black/60"
    >
      <div className="p-[20px] flex flex-col gap-[12px]">
        <h2 id="remove-site" className="text-[16px] font-medium break-words">Remove {siteLabel(site).name}?</h2>
        <p className="text-text-2">Pass deletes the site with all its requests, drafts and logs. This can’t be undone. If an agent is working on it, the run is cancelled.</p>
        <p className="text-muted">The live site and the repository <span className="text-text-2 break-all">{site.repo}</span> on GitHub stay as they are.</p>
        {error && <p role="alert" className="rise text-[13px] text-danger">{error}</p>}
        <div className="mt-[4px] flex justify-end gap-[8px]">
          <button autoFocus onClick={close} disabled={status === 'done'} data-look="plain" className="act h-[36px] px-[14px] rounded-[8px] border border-line bg-transparent text-[13px]">Cancel</button>
          <ActionButton look="danger" status={status} onClick={remove} busy="Removing…" done="Removed" failed="Not removed">Remove site</ActionButton>
        </div>
      </div>
    </dialog>
  );
}
