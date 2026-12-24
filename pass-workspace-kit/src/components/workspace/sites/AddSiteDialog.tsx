'use client';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { client, type ApiRepo, type ApiRepos, type ApiSite } from '@/lib/engine/client';
import { api, ui, useWorkspace } from '@/lib/store';
import { ArrowLeft, ArrowUpRight, Close, Search, Spinner } from '../icons';

const reason = (err: unknown) => (err instanceof Error ? err.message : String(err));

/** A repository to choose. `repo` is missing when a connected one is no longer open to Pass on GitHub. */
type Choice = { name: string; repo?: ApiRepo; site?: ApiSite };

function choices(repos: ApiRepo[], sites: ApiSite[]): Choice[] {
  const siteOf = new Map(sites.map((s) => [s.github_repo_id, s]));
  const reachable = new Set(repos.map((r) => r.id));
  return [
    ...sites.filter((s) => !reachable.has(s.github_repo_id)).map((s) => ({ name: s.repo, site: s })),
    ...repos.map((r) => ({ name: r.full_name, repo: r, site: siteOf.get(r.id) })),
  ];
}

export function AddSiteDialog() {
  const sites = useWorkspace((s) => s.sites);
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<ApiRepos | null>(null);
  const [error, setError] = useState('');
  const [tries, setTries] = useState(0);
  const [picked, setPicked] = useState<Choice | null>(null);

  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal(); }, []);

  // Read again when the person comes back from GitHub, where they may have added repositories.
  useEffect(() => {
    let gone = false;
    const read = () => client.getRepos().then(
      (d) => { if (!gone) { setData(d); setError(''); } },
      (err) => { if (!gone) setError(reason(err)); },
    );
    void read();
    window.addEventListener('focus', read);
    return () => { gone = true; window.removeEventListener('focus', read); };
  }, [tries]);

  const close = () => dialog.current?.close();
  return (
    <dialog
      ref={dialog} aria-label="Add site" onClose={() => ui.setAdding(false)}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}
      className="m-auto p-0 w-[480px] max-w-[calc(100vw-40px)] rounded-[16px] border border-line bg-surface text-text font-sans text-[14px] leading-[21px] backdrop:bg-black/60"
    >
      <div className="flex flex-col">
        <div className="h-[56px] flex-none pl-[20px] pr-[12px] border-b border-line-soft flex items-center gap-[10px]">
          {picked && (
            <button onClick={() => setPicked(null)} aria-label="Back to the repositories" className="ease row w-[30px] h-[30px] -ml-[8px] flex-none rounded-[7px] border-0 bg-transparent text-muted grid place-items-center"><ArrowLeft size={15} /></button>
          )}
          <h2 className="min-w-0 text-[15px] font-medium whitespace-nowrap overflow-hidden text-ellipsis">{picked ? picked.name : 'Add site'}</h2>
          <button onClick={close} aria-label="Close" className="ease row ml-auto w-[30px] h-[30px] flex-none rounded-[7px] border-0 bg-transparent text-muted grid place-items-center"><Close size={14} /></button>
        </div>
        {picked
          ? <SiteForm choice={picked} onDone={close} />
          : <RepoPicker data={data} error={error} sites={sites} onPick={setPicked} onRetry={() => { setError(''); setTries(tries + 1); }} />}
      </div>
    </dialog>
  );
}

function RepoPicker({ data, error, sites, onPick, onRetry }: {
  data: ApiRepos | null; error: string; sites: ApiSite[]; onPick: (c: Choice) => void; onRetry: () => void;
}) {
  const [q, setQ] = useState('');
  if (!data) {
    return (
      <div className="min-h-[180px] p-[20px] grid place-items-center text-center text-muted">
        {error ? (
          <div className="flex flex-col items-center gap-[14px]">
            <p role="alert">{error}</p>
            <button onClick={onRetry} className="h-[36px] px-[14px] rounded-[8px] border border-line bg-transparent text-text text-[13px]">Try again</button>
          </div>
        ) : <p role="status" className="flex items-center gap-[10px]"><Spinner />Reading your repositories…</p>}
      </div>
    );
  }

  const all = choices(data.repos, sites);
  const wanted = q.trim().toLowerCase();
  const found = all.filter((c) => c.name.toLowerCase().includes(wanted));
  if (!all.length) {
    return (
      <div className="p-[20px] flex flex-col gap-[16px]">
        <p className="text-muted">Pass isn’t installed on your GitHub account yet. Install it and choose the repositories it may change. They will appear here when you come back.</p>
        {data.install_url && (
          <a href={data.install_url} target="_blank" rel="noopener noreferrer" className="self-start h-[40px] px-[16px] rounded-[8px] bg-accent text-on-accent font-semibold flex items-center gap-[8px]">
            Install Pass on GitHub<ArrowUpRight size={13} />
          </a>
        )}
      </div>
    );
  }
  return (
    <>
      <label className="m-[12px] mb-[6px] h-[38px] px-[12px] rounded-[8px] border border-line flex items-center gap-[10px]">
        <Search size={13} className="flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
        <input
          autoFocus aria-label="Search repositories" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search repositories"
          className="flex-1 min-w-0 h-[34px] border-0 bg-transparent outline-none text-text"
        />
      </label>
      <ul className="m-0 px-[12px] pb-[8px] h-[320px] overflow-y-auto list-none">
        {found.map((c) => {
          const readOnly = !c.site && !c.repo?.can_write;
          const note = c.site ? (c.repo ? 'Connected' : 'No access on GitHub') : readOnly ? 'Read only' : c.repo?.private ? 'Private' : '';
          return (
            <li key={c.name}>
              <button
                onClick={() => onPick(c)} disabled={readOnly} title={readOnly ? 'You need write access to this repository' : c.name}
                className="ease row w-full h-[40px] px-[10px] rounded-[7px] border-0 bg-transparent text-left flex items-center gap-[10px] disabled:opacity-50"
              >
                <span className="flex-1 min-w-0 whitespace-nowrap overflow-hidden text-ellipsis">{c.name}</span>
                <span className="flex-none text-[12px] text-subtle">{note}</span>
              </button>
            </li>
          );
        })}
        {!found.length && <li className="py-[10px] px-[10px] text-muted">Nothing matches “{q.trim()}”.</li>}
      </ul>
      {data.install_url && (
        <p className="py-[14px] px-[20px] border-t border-line-soft text-[13px] text-muted">
          Can’t find a repository?{' '}
          <a href={data.install_url} target="_blank" rel="noopener noreferrer" className="text-text underline underline-offset-[3px]">Give Pass access on GitHub</a>
        </p>
      )}
      {error && <p role="alert" className="px-[20px] pb-[14px] text-[13px] text-warn">{error}</p>}
    </>
  );
}

function SiteForm({ choice: { repo, site }, onDone }: { choice: Choice; onDone: () => void }) {
  const [url, setUrl] = useState(site ? site.production_url || '' : repo?.homepage || '');
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const [error, setError] = useState('');

  const run = async (work: () => Promise<void> | undefined) => {
    setBusy(true);
    setError('');
    try { await work(); onDone(); } catch (err) { setError(reason(err)); setBusy(false); }
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (repo) void run(() => api?.connectSite({ installation_id: repo.installation_id, repo_id: repo.id, production_url: url.trim() }));
  };

  return (
    <form onSubmit={save} className="p-[20px] flex flex-col gap-[16px]">
      {repo ? (
        <label className="flex flex-col gap-[6px]">
          <span className="text-[13px] font-medium">Site address</span>
          <input
            autoFocus value={url} onChange={(e) => setUrl(e.target.value)} placeholder="example.com" inputMode="url" autoComplete="off"
            className="h-[38px] px-[12px] rounded-[8px] border border-line bg-bg text-text outline-none focus:border-accent-line"
          />
          <span className="text-[13px] text-muted">The page visitors see. Pass opens it in Live mode. You can add it later.</span>
        </label>
      ) : <p className="text-muted">Pass can’t reach this repository on GitHub any more. Give it access again, or remove the site.</p>}
      {error && <p role="alert" className="text-[13px] text-warn">{error}</p>}
      <div className="flex items-center gap-[8px]">
        {repo && (
          <button type="submit" disabled={busy} className="h-[38px] px-[16px] rounded-[8px] border-0 bg-accent text-on-accent font-semibold disabled:opacity-60">
            {site ? 'Save address' : 'Add site'}
          </button>
        )}
        {site && (
          <button
            type="button" disabled={busy} onClick={() => (sure ? void run(() => api?.removeSite(site.id)) : setSure(true))}
            className="ml-auto h-[38px] px-[14px] rounded-[8px] border border-line bg-transparent text-[13px] text-muted disabled:opacity-60"
          >
            {sure ? 'Yes, remove it' : 'Remove from Pass'}
          </button>
        )}
      </div>
      {sure && <p className="text-[13px] text-muted">Pass deletes the site with all its requests, drafts and logs. This can’t be undone. The repository on GitHub stays as it is.</p>}
    </form>
  );
}
