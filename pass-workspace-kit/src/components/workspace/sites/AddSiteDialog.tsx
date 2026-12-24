'use client';
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { useAction } from '@/lib/action';
import type { ApiRepo, ApiRepos, ApiSite } from '@/lib/engine/client';
import { ago } from '@/lib/format';
import { expectRepos, readRepos, useRepos } from '@/lib/repos';
import { stackOf } from '@/lib/stacks';
import { api, ui, useWorkspace } from '@/lib/store';
import { ActionButton, Either } from '../ActionButton';
import { closeDialog } from '../dialog';
import { ArrowLeft, ArrowUpRight, Close, Lock, Search } from '../icons';
import { RepoIcon } from './RepoIcon';

/** A repository to choose. `repo` is missing when a connected one is no longer open to Pass on GitHub. */
type Choice = { name: string; repo?: ApiRepo; site?: ApiSite };

/** The one that was changed last is first: most likely it is the one that is wanted. */
function choices(repos: ApiRepo[], sites: ApiSite[]): Choice[] {
  const siteOf = new Map(sites.map((s) => [s.github_repo_id, s]));
  const reachable = new Set(repos.map((r) => r.id));
  return [
    ...sites.filter((s) => !reachable.has(s.github_repo_id)).map((s) => ({ name: s.repo, site: s })),
    ...repos.map((r) => ({ name: r.full_name, repo: r, site: siteOf.get(r.id) }))
      .sort((a, b) => (b.repo.pushed_at ?? '').localeCompare(a.repo.pushed_at ?? '')),
  ];
}

export function AddSiteDialog() {
  const sites = useWorkspace((s) => s.sites);
  const { data, settled, error } = useRepos();
  const dialog = useRef<HTMLDialogElement>(null);
  const [picked, setPicked] = useState<Choice | null>(null);

  useEffect(() => {
    const d = dialog.current;
    if (!d || d.open) return;
    d.showModal();
    d.querySelector('input')?.focus(); // the browser would take the cross, which comes first
  }, []);

  // Read again when the person comes back from GitHub, where they may have added repositories.
  useEffect(() => {
    expectRepos();
    const again = () => void readRepos().catch(() => {});
    window.addEventListener('focus', again);
    return () => window.removeEventListener('focus', again);
  }, []);

  const close = () => void closeDialog(dialog.current);
  return (
    <dialog
      ref={dialog} aria-label="Add site" onClose={() => ui.setAdding(false)}
      onCancel={(e) => { e.preventDefault(); close(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}
      className="m-auto p-0 w-[520px] max-w-[calc(100vw-40px)] rounded-[16px] border border-line bg-surface text-text font-sans text-[14px] leading-[20px] backdrop:bg-black/60"
    >
      <div className="flex flex-col">
        <div className="h-[56px] flex-none pl-[20px] pr-[12px] flex items-center gap-[8px]">
          {picked && (
            <button onClick={() => setPicked(null)} aria-label="Back to the repositories" className="ease row w-[32px] h-[32px] -ml-[8px] flex-none rounded-[8px] border-0 bg-transparent text-muted grid place-items-center"><ArrowLeft size={16} /></button>
          )}
          <h2 className="min-w-0 text-[16px] leading-[24px] font-medium truncate">{picked?.site ? 'Site settings' : 'Add site'}</h2>
          <button onClick={close} aria-label="Close" className="ease row ml-auto w-[32px] h-[32px] flex-none rounded-[8px] border-0 bg-transparent text-muted grid place-items-center"><Close size={14} /></button>
        </div>
        {picked
          ? <SiteForm choice={picked} onDone={close} />
          : <RepoPicker data={data} settled={settled} error={error} sites={sites} onPick={setPicked} />}
      </div>
    </dialog>
  );
}

const LIST = 'm-0 px-[12px] pb-[8px] h-[min(424px,52vh)]';
const ROW = 'w-full h-[52px] px-[8px] rounded-[10px] flex items-center gap-[12px]';

/** The arrow keys go through the list, from the search field too. */
function walk(e: KeyboardEvent<HTMLElement>) {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  const stops = [...e.currentTarget.querySelectorAll<HTMLElement>('input, li button:not(:disabled)')];
  const at = stops.indexOf(document.activeElement as HTMLElement);
  const next = stops[at + (e.key === 'ArrowDown' ? 1 : -1)];
  if (at < 0 || !next) return;
  e.preventDefault();
  next.focus();
}

function RepoPicker({ data, settled, error, sites, onPick }: {
  data: ApiRepos | null; settled: boolean; error: string; sites: ApiSite[]; onPick: (c: Choice) => void;
}) {
  const [q, setQ] = useState('');
  const [now] = useState(Date.now);
  const again = useAction();
  const all = data ? choices(data.repos, sites) : [];
  if (data && !all.length) {
    return (
      <div className="px-[20px] pt-[4px] pb-[20px] flex flex-col gap-[16px]">
        <p className="text-muted">Pass isn’t installed on your GitHub account yet. Install it and choose the repositories it may change. They will appear here when you come back.</p>
        {data.install_url && (
          <a href={data.install_url} target="_blank" rel="noopener noreferrer" className="self-start h-[40px] px-[16px] rounded-[8px] bg-accent text-on-accent font-semibold flex items-center gap-[8px]">
            Install Pass on GitHub<ArrowUpRight size={13} />
          </a>
        )}
      </div>
    );
  }

  const wanted = q.trim().toLowerCase();
  const found = all.filter((c) => c.name.toLowerCase().includes(wanted) || (!!c.repo && !!stackOf(c.repo)?.name.toLowerCase().includes(wanted)));
  const first = found.find((c) => c.site || c.repo?.can_write);
  const owners = new Set(all.map((c) => c.name.split('/')[0])).size;
  return (
    <div onKeyDown={walk}>
      <label className="mx-[12px] mb-[8px] h-[40px] px-[12px] rounded-[10px] border border-line bg-bg flex items-center gap-[10px] focus-within:border-accent-line">
        <Search size={14} className="flex-none" stroke="none" style={{ stroke: 'var(--subtle)' }} />
        <input
          autoFocus aria-label="Search repositories" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search repositories"
          onKeyDown={(e) => { if (e.key === 'Enter' && wanted && first) { e.preventDefault(); onPick(first); } }}
          className="flex-1 min-w-0 h-[36px] border-0 bg-transparent outline-none text-text"
        />
      </label>
      {data ? (
        <ul className={LIST + ' overflow-y-auto list-none'}>
          {found.map((c) => <li key={c.name}><RepoRow choice={c} owner={owners > 1} settled={settled} now={now} onPick={() => onPick(c)} /></li>)}
          {!found.length && <li className="py-[12px] px-[8px] text-muted">Nothing matches “{q.trim()}”</li>}
        </ul>
      ) : error ? (
        <div className={LIST + ' flex flex-col items-center justify-center gap-[16px] text-center text-muted'}>
          <p role="alert" className="max-w-[38ch] text-balance">{error}</p>
          <ActionButton look="plain" status={again.status} onClick={() => void again.start(readRepos)} busy="Reading…" done="Done" failed="No answer">Try again</ActionButton>
        </div>
      ) : (
        <div role="status" aria-label="Reading your repositories" className={LIST + ' overflow-hidden'}>
          {[132, 96, 168, 112, 148, 88, 124, 160].map((w, i) => (
            <div key={i} className={ROW}><span className="pulse w-[36px] h-[36px] flex-none rounded-[8px] bg-surface-2" /><span className="pulse h-[10px] rounded-[4px] bg-surface-2" style={{ width: w }} /></div>
          ))}
        </div>
      )}
      {/* The place of the line below, so the window does not grow when the list is there. */}
      {!data && <div className="h-[53px]" />}
      {data?.install_url && (
        <p className="py-[16px] px-[20px] border-t border-line-soft text-[13px] text-muted">
          Can’t find a repository?{' '}
          <a href={data.install_url} target="_blank" rel="noopener noreferrer" className="text-text underline decoration-[#5a5a5a] underline-offset-[4px] hover:decoration-text">Give Pass access on GitHub</a>
        </p>
      )}
      {data && error && <p role="alert" className="px-[20px] pb-[16px] text-[13px] text-danger">{error}</p>}
    </div>
  );
}

/** `owner`: there are repositories of several people or teams, so it matters whose this one is. */
function RepoRow({ choice: { name, repo, site }, owner, settled, now, onPick }: { choice: Choice; owner: boolean; settled: boolean; now: number; onPick: () => void }) {
  const readOnly = !site && !repo?.can_write;
  return (
    <button
      onClick={onPick} disabled={readOnly} title={readOnly ? 'You need write access to this repository' : name}
      className={ROW + ' row border-0 bg-transparent text-left disabled:opacity-50'}
    >
      <Facts name={name} repo={repo} site={site} owner={owner} settled={settled} />
      <span className="flex-none text-[12px] leading-[16px] text-subtle">
        {site ? (repo ? <span className="text-text-2">Connected</span> : 'No access on GitHub') : readOnly ? 'Read only' : repo?.pushed_at && ago(Date.parse(repo.pushed_at), now)}
      </span>
    </button>
  );
}

function Facts({ name, repo, site, owner, settled, more }: Choice & { owner: boolean; settled: boolean; more?: ReactNode }) {
  const [whose, own] = name.split('/');
  const known = settled || !repo || repo.is_site !== null;
  const stack = repo && known ? stackOf(repo) : null;
  return (
    <>
      <RepoIcon repo={repo} site={site} logo={stack?.logo} known={known} />
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-[6px]">
          <span className="min-w-0 truncate">{owner && <span className="text-muted">{whose}/</span>}{own}</span>
          {repo?.private && <span title="Private" className="flex-none text-subtle"><Lock /><span className="sr-only">Private</span></span>}
        </span>
        {(stack || more || !known) && (
          <span className="block h-[16px] truncate text-[12px] leading-[16px] text-muted">
            {!known ? <span className="pulse inline-block w-[56px] h-[8px] rounded-[4px] bg-surface-2" /> : <span className="appear">{stack?.name}{stack && more && ' · '}{more}</span>}
          </span>
        )}
      </span>
    </>
  );
}

function SiteForm({ choice: { name, repo, site }, onDone }: { choice: Choice; onDone: () => void }) {
  const [url, setUrl] = useState(site ? site.production_url || '' : repo?.homepage || '');
  const [sure, setSure] = useState(false);
  const saving = useAction({ closes: true });
  const removing = useAction({ closes: true });
  const error = saving.error || removing.error;
  const settled = (ok: boolean) => { if (ok) onDone(); };

  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!repo || removing.working) return;
    void saving.start(() => api?.connectSite({ installation_id: repo.installation_id, repo_id: repo.id, production_url: url.trim() }), settled);
  };

  return (
    <form onSubmit={save} className="px-[20px] pt-[4px] pb-[20px] flex flex-col gap-[20px]">
      <div className="p-[11px] rounded-[12px] border border-line-soft bg-bg flex items-center gap-[12px]">
        <Facts name={name} repo={repo} site={site} owner settled more={repo?.default_branch ?? site?.default_branch} />
        <a href={'https://github.com/' + name} target="_blank" rel="noopener noreferrer" aria-label="Open the repository on GitHub" title="Open on GitHub" className="ease row w-[32px] h-[32px] flex-none rounded-[8px] text-muted grid place-items-center"><ArrowUpRight size={14} /></a>
      </div>
      {repo && !site && repo.is_site === false && <p className="text-[13px] text-muted">This doesn’t look like a website. Pass can change it, but a preview appears only if the repository deploys one.</p>}
      {repo ? (
        <label className="flex flex-col gap-[6px]">
          <span className="text-[13px] font-medium">Site address</span>
          <input
            autoFocus value={url} onChange={(e) => setUrl(e.target.value)} placeholder="example.com" inputMode="url" autoComplete="off"
            className="h-[40px] px-[12px] rounded-[10px] border border-line bg-bg text-text outline-none focus:border-accent-line"
          />
          <span className="text-[13px] text-muted">The page visitors see. Pass opens it in Live mode. You can add it later.</span>
        </label>
      ) : <p className="text-muted">Pass can’t reach this repository on GitHub any more. Give it access again, or remove the site.</p>}
      {error && <p role="alert" className="rise text-[13px] text-danger">{error}</p>}
      <div className="flex items-center gap-[8px]">
        {repo && (
          <ActionButton
            type="submit" size="l" status={saving.status} disabled={removing.working}
            busy={site ? 'Saving…' : 'Connecting…'} done={site ? 'Saved' : 'Connected'} failed={site ? 'Not saved' : 'Not connected'}
          >
            {site ? 'Save address' : 'Add site'}
          </ActionButton>
        )}
        {site && (
          <ActionButton
            size="l" look={sure ? 'danger' : 'plain'} className="ml-auto" status={removing.status} disabled={saving.working}
            onClick={() => (sure ? void removing.start(() => api?.removeSite(site.id), settled) : setSure(true))}
            busy="Removing…" done="Removed" failed="Not removed"
          >
            <Either second={sure}>{['Remove from Pass', 'Yes, remove it']}</Either>
          </ActionButton>
        )}
      </div>
      {sure && <p className="text-[13px] text-muted">Pass deletes the site with all its requests, drafts and logs. This can’t be undone. The repository on GitHub stays as it is.</p>}
    </form>
  );
}
