import { useEffect, useRef, useState } from 'react';
import type { ApiSite } from '@/lib/engine/client';
import { siteLabel } from '@/lib/site';
import { api, ui } from '@/lib/store';
import { Spinner } from '../icons';

/** Asks before a site and everything Pass keeps about it are deleted. */
export function RemoveSiteDialog({ site }: { site: ApiSite }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal(); }, []);

  const close = () => dialog.current?.close();
  const remove = async () => {
    setBusy(true);
    setError('');
    try { await api?.removeSite(site.id); close(); } catch (err) { setError(err instanceof Error ? err.message : String(err)); setBusy(false); }
  };

  return (
    <dialog
      ref={dialog} aria-labelledby="remove-site" onClose={() => ui.setRemoving(null)}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}
      className="m-auto p-0 w-[420px] max-w-[calc(100vw-40px)] rounded-[16px] border border-line bg-surface text-text font-sans text-[14px] leading-[21px] backdrop:bg-black/60"
    >
      <div className="p-[20px] flex flex-col gap-[12px]">
        <h2 id="remove-site" className="text-[16px] font-medium break-words">Remove {siteLabel(site).name}?</h2>
        <p className="text-text-2">Pass deletes the site with all its requests, drafts and logs. This can’t be undone. If Claude is working on it, the run is cancelled.</p>
        <p className="text-muted">The live site and the repository <span className="text-text-2 break-all">{site.repo}</span> on GitHub stay as they are.</p>
        {error && <p role="alert" className="text-[13px] text-warn">{error}</p>}
        <div className="mt-[4px] flex justify-end gap-[8px]">
          <button autoFocus onClick={close} className="h-[36px] px-[14px] rounded-[8px] border border-line bg-transparent text-[13px]">Cancel</button>
          <button onClick={() => void remove()} disabled={busy} className="h-[36px] px-[14px] rounded-[8px] border-0 bg-danger text-white text-[13px] font-semibold flex items-center gap-[8px] disabled:opacity-60">
            {busy && <Spinner size={13} current />}Remove site
          </button>
        </div>
      </div>
    </dialog>
  );
}
