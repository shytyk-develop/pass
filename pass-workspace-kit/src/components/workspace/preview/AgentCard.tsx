'use client';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { client, type ApiAgent, type ApiSite } from '@/lib/engine/client';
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
  const [agent, setAgent] = useState<ApiAgent | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const turn = useRef(0); // a slow answer must not replace a newer one

  const run = async (ask: (siteId: string) => Promise<ApiAgent>) => {
    const n = ++turn.current;
    try {
      const next = await ask(site.id);
      if (n === turn.current) { setAgent(next); setError(''); }
    } catch (err) {
      if (n === turn.current) setError(err instanceof Error ? err.message : String(err));
    }
  };
  const act = async (ask: (siteId: string) => Promise<ApiAgent>) => { setBusy(true); await run(ask); setBusy(false); };

  // Look again when the person comes back from GitHub, where they merge the pull request.
  const look = useRef(() => {});
  useEffect(() => { look.current = () => { if (!busy) void run(client.getAgent); }; });
  useEffect(() => {
    const again = () => look.current();
    again();
    window.addEventListener('focus', again);
    return () => window.removeEventListener('focus', again);
  }, []);

  const [label, color] = agent ? STATE[agent.state] : [error ? 'Unknown' : 'Checking…', 'var(--muted)'];
  return (
    <section aria-label="Claude" className="col-span-full border border-line rounded-[12px] bg-bg overflow-hidden">
      <div className="h-[44px] px-[14px] bg-surface border-b border-line-soft flex items-center gap-[8px]">
        <span className="font-medium">Claude</span>
        <span role="status" className="mono ease ml-auto text-[12px]" style={{ color }}>{label}</span>
      </div>
      <div className="p-[14px] flex flex-col items-start gap-[12px] text-[13px] text-muted">
        {agent && <Body agent={agent} repo={site.repo} busy={busy} onEnable={() => void act(client.enableAgent)} onConfirm={() => void act(client.confirmAgent)} />}
        {!agent && !error && <p className="flex items-center gap-[10px]"><Spinner size={13} />Looking at the repository…</p>}
        {error && <p role="alert" className="text-warn">{error}</p>}
        {!agent && error && <button onClick={() => void act(client.getAgent)} disabled={busy} className="h-[32px] px-[12px] rounded-[8px] border border-line bg-transparent text-text">Try again</button>}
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
