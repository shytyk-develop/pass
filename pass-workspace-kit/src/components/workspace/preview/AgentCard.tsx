'use client';
import { useState, type ReactNode } from 'react';
import type { ApiAgent, ApiSite } from '@/lib/engine/client';
import { bindAgent } from '@/lib/focus';
import { api, useWorkspace } from '@/lib/store';
import { ArrowUpRight, Spinner } from '../icons';

const STATE: Record<ApiAgent['state'], [label: string, color: string]> = {
  not_connected: ['Not connected', 'var(--muted)'],
  waiting_merge: ['Waiting for merge', 'var(--accent-text)'],
  needs_token: ['Token needed', 'var(--warn)'],
  ready: ['Ready', 'var(--ok)'],
};
const PRIMARY = 'h-[36px] px-[14px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold flex items-center gap-[8px] disabled:opacity-60';
const LINK = 'text-text underline underline-offset-[3px] inline-flex items-center gap-[4px]';

/** Claude in the site's own GitHub Actions: where its setup stands and what to do next. */
export function AgentCard({ site }: { site: ApiSite }) {
  const agent = useWorkspace((s) => s.agent);
  const error = useWorkspace((s) => s.agentError);
  const [busy, setBusy] = useState(false);
  const act = async (what?: 'enable' | 'confirm') => { setBusy(true); await api?.askAgent(what); setBusy(false); };

  const [label, color] = agent ? STATE[agent.state] : [error ? 'Unknown' : 'Checking…', 'var(--muted)'];
  return (
    <section ref={bindAgent} aria-label="Claude" className="col-span-full border border-line rounded-[12px] bg-bg overflow-hidden">
      <div className="h-[44px] px-[14px] bg-surface border-b border-line-soft flex items-center gap-[8px]">
        <span className="font-medium">Claude</span>
        <span role="status" className="mono ease ml-auto text-[12px]" style={{ color }}>{label}</span>
      </div>
      <div className="p-[14px] flex flex-col items-start gap-[12px] text-[13px] text-muted">
        {agent && <Body agent={agent} repo={site.repo} busy={busy} onEnable={() => void act('enable')} onConfirm={() => void act('confirm')} />}
        {agent?.public && <p className="text-warn">This repository is public: anyone can read the text of your tasks and the log of every run.</p>}
        {!agent && !error && <p className="flex items-center gap-[10px]"><Spinner size={13} />Looking at the repository…</p>}
        {error && <p role="alert" className="text-warn">{error}</p>}
        {!agent && error && <button onClick={() => void act()} disabled={busy} className="h-[32px] px-[12px] rounded-[8px] border border-line bg-transparent text-text">Try again</button>}
      </div>
    </section>
  );
}

function Body({ agent, repo, busy, onEnable, onConfirm }: { agent: ApiAgent; repo: string; busy: boolean; onEnable: () => void; onConfirm: () => void }) {
  const pull = agent.pr_url && <Out href={agent.pr_url}>Pull request #{agent.pr_number}</Out>;
  if (agent.state === 'not_connected') {
    return (
      <>
        <p>
          {agent.outdated
            ? <>The workflow file in {repo} differs from the one Pass uses. Pass can open a pull request that brings it up to date.</>
            : <>Let Claude work on this site in your own GitHub Actions. Pass opens a pull request with one file, and nothing changes until you merge it.</>}
        </p>
        <button onClick={onEnable} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}{agent.outdated ? 'Update the file' : 'Enable Claude'}</button>
      </>
    );
  }
  if (agent.state === 'waiting_merge') {
    return <><p>Merge the pull request on GitHub, then come back here.</p><p>{pull}</p></>;
  }
  if (agent.state === 'ready') {
    return <><p className="text-[12px] leading-[16px]">Token will be checked on the first run</p>{pull && <p>{pull}</p>}</>;
  }

  const apiKey = agent.secret_name === 'ANTHROPIC_API_KEY';
  const it = apiKey ? 'key' : 'token';
  return (
    <>
      {agent.problem && (
        <p className="text-warn">
          {agent.problem === 'missing'
            ? <>The last run found no {it} under this name in the repository’s secrets.</>
            : <>Claude didn’t accept the {it} on the last run. It may have expired or been copied incompletely. Create a new one and replace the old one.</>}
        </p>
      )}
      <ol className="m-0 p-0 list-none flex flex-col gap-[10px]">
        <Step n={1}>
          {apiKey
            ? <>Create an API key in the Claude Console.</>
            : <>Run <Code>claude setup-token</Code> in your terminal and approve it in the browser. It needs a paid Claude plan, and the token works for a year.</>}
        </Step>
        <Step n={2}>
          Save the {it} on GitHub under the name <Code>{agent.secret_name}</Code>{' '}
          <Out href={'https://github.com/' + repo + '/settings/secrets/actions'}>Open repository secrets</Out>
        </Step>
      </ol>
      <p className="text-text-2">Never paste the {it} into Pass, not even in the chat. Pass doesn’t need it and will never ask for it.</p>
      <div className="flex flex-wrap items-center gap-[14px]">
        <button onClick={onConfirm} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}I’ve added it</button>
        {pull}
      </div>
    </>
  );
}

const Out = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className={LINK}>{children}<ArrowUpRight size={12} /></a>
);

const Code = ({ children }: { children: ReactNode }) => (
  <code className="mono px-[6px] py-[2px] rounded-[5px] bg-surface-2 text-text text-[12px] break-all select-all">{children}</code>
);

const Step = ({ n, children }: { n: number; children: ReactNode }) => (
  <li className="flex gap-[10px]">
    <span className="mono w-[20px] h-[20px] flex-none rounded-full border border-line grid place-items-center text-[11px]">{n}</span>
    <span className="min-w-0">{children}</span>
  </li>
);
