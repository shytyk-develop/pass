'use client';
import { useState, type ReactNode } from 'react';
import type { AgentStep } from '@/lib/engine/api';
import type { ApiAgent, ApiSite } from '@/lib/engine/client';
import { bindAgent } from '@/lib/focus';
import { api, useWorkspace } from '@/lib/store';
import { ArrowUpRight, Spinner } from '../icons';

/** The next step is the card's title; once there is none, it says “Ready”. */
const STATE: Record<ApiAgent['state'], [title: string, label: string, color: string]> = {
  not_connected: ['Enable Claude', '', ''],
  changed: ['Enable Claude', 'File changed', 'var(--warn)'],
  blocked: ['Enable Claude', 'Blocked by GitHub', 'var(--warn)'],
  needs_token: ['Add your token', '', ''],
  ready: ['Claude', 'Ready', 'var(--ok)'],
};
const PRIMARY = 'h-[36px] px-[14px] rounded-[8px] border-0 bg-accent text-on-accent text-[13px] font-semibold flex items-center gap-[8px] disabled:opacity-60';
const LINK = 'text-text underline underline-offset-[3px] inline-flex items-center gap-[4px]';

/** Claude in the site's own GitHub Actions: where its setup stands and what to do next. */
export function AgentCard({ site }: { site: ApiSite }) {
  const agent = useWorkspace((s) => s.agent);
  const error = useWorkspace((s) => s.agentError);
  const [busy, setBusy] = useState(false);
  const act = async (what?: AgentStep) => { setBusy(true); await api?.askAgent(what); setBusy(false); };

  const [title, label, color] = agent ? STATE[agent.state] : ['Claude', error ? 'Unknown' : 'Checking…', 'var(--muted)'];
  return (
    <section ref={bindAgent} aria-label="Claude" className="col-span-full border border-line rounded-[12px] bg-bg overflow-hidden">
      <div className="h-[44px] px-[14px] bg-surface border-b border-line-soft flex items-center gap-[8px]">
        <span className="font-medium">{title}</span>
        <span role="status" className="mono ease ml-auto text-[12px]" style={{ color }}>{label}</span>
      </div>
      <div className="p-[14px] flex flex-col items-start gap-[12px] text-[13px] text-muted">
        {agent && <Body agent={agent} repo={site.repo} busy={busy} act={(what) => void act(what)} />}
        {agent?.public && <p className="text-warn">This repository is public: anyone can read the text of your tasks and the log of every run.</p>}
        {!agent && !error && <p className="flex items-center gap-[10px]"><Spinner size={13} />Looking at the repository…</p>}
        {error && <p role="alert" className="text-warn">{error}</p>}
        {!agent && error && <button onClick={() => void act()} disabled={busy} className="h-[32px] px-[12px] rounded-[8px] border border-line bg-transparent text-text">Try again</button>}
      </div>
    </section>
  );
}

function Body({ agent, repo, busy, act }: { agent: ApiAgent; repo: string; busy: boolean; act: (what: AgentStep) => void }) {
  const pull = agent.pr_url && <Out href={agent.pr_url}>pull request #{agent.pr_number}</Out>;
  if (agent.state === 'not_connected') {
    return (
      <div className="flex flex-wrap items-center gap-x-[14px] gap-y-[10px]">
        <button onClick={() => act('enable')} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}{busy ? 'Enabling…' : 'Enable Claude'}</button>
        <p className="flex-1 min-w-[200px]">Pass will add one file to your repository and keep it up to date.</p>
      </div>
    );
  }
  if (agent.state === 'changed') {
    return (
      <>
        <p>
          The workflow file <Code>.github/workflows/pass-agent.yml</Code> in {repo} differs from Pass’s version, so Claude
          doesn’t run here. Replace it? The changes made to that file will be lost.
        </p>
        {pull && <Held agent={agent} pull={pull} />}
        <button onClick={() => act('replace')} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}Replace with Pass’s version</button>
      </>
    );
  }
  if (agent.state === 'blocked') {
    return (
      <>
        <Held agent={agent} pull={pull} />
        <button onClick={() => act('enable')} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}Try again</button>
      </>
    );
  }
  if (agent.state === 'ready') return <p className="text-[12px] leading-[16px]">Token will be checked on the first run</p>;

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
        <button onClick={() => act('confirm')} disabled={busy} className={PRIMARY}>{busy && <Spinner size={13} />}I’ve added it</button>
      </div>
    </>
  );
}

/** Why Pass's file is not in the repository yet, and how to get it there by hand. */
const Held = ({ agent, pull }: { agent: ApiAgent; pull: ReactNode }) => (
  <>
    <p>GitHub didn’t let Pass put its file into the main branch. Usually the branch is protected, or its checks haven’t passed yet.</p>
    {agent.reason && <p className="text-warn">GitHub says: {agent.reason}</p>}
    <p>Merge {pull} on GitHub and come back here, or try again once the checks are done.</p>
  </>
);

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
