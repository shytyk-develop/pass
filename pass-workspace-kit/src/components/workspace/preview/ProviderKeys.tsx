'use client';
import { useState, type ReactNode } from 'react';
import { FAILED, useAction } from '@/lib/action';
import type { ApiAgent, ApiSite, ApiSiteKey } from '@/lib/engine/client';
import { hasFile, keyWord, type Provider } from '@/lib/models';
import { api, ui, useWorkspace } from '@/lib/store';
import { ActionButton } from '../ActionButton';
import { Fold } from '../Grow';
import { AgentMark, Warn } from '../icons';
import { Out, QUIET } from './WindowParts';

export const Code = ({ children }: { children: ReactNode }) => (
  <code className="mono px-[6px] py-[2px] rounded-[5px] box-decoration-clone bg-surface-2 text-text text-[12px] [overflow-wrap:anywhere] select-all">{children}</code>
);

export const secretsOf = (repo: string) => 'https://github.com/' + repo + '/settings/secrets/actions';

/** Every provider with its key on this site. One of them is enough. */
export function ProviderKeys({ site, agent }: { site: ApiSite; agent: ApiAgent }) {
  const providers = useWorkspace((s) => s.catalogue?.providers);
  const chosen = useWorkspace((s) => s.choice.provider);
  const asked = useWorkspace((s) => s.keyFor);
  const file = hasFile(agent);
  // Unless somebody has said which: the one that the next message would need.
  const open = asked ?? (agent.providers.find((k) => k.id === chosen && !k.ready)?.id ?? '');
  return (
    <ul aria-label="Providers" className="m-0 p-0 list-none rounded-[12px] border border-line-soft">
      {providers?.map((p, i) => {
        const mine = agent.providers.find((k) => k.id === p.id);
        return mine && (
          <li key={p.id} className={i ? 'border-t border-line-soft' : ''}>
            <ProviderRow site={site} provider={p} mine={mine} file={file} open={file && open === p.id} />
          </li>
        );
      })}
    </ul>
  );
}

function ProviderRow({ site, provider, mine, file, open }: { site: ApiSite; provider: Provider; mine: ApiSiteKey; file: boolean; open: boolean }) {
  const key = provider.keys.find((k) => k.auth === mine.auth) ?? provider.keys[0];
  const word = keyWord(key.auth);
  const [state, color] = mine.ready ? ['Ready', 'var(--ok)'] : mine.problem === 'missing' ? ['No ' + word + ' found', 'var(--danger)'] : mine.problem ? ['The ' + word + ' was refused', 'var(--danger)'] : ['No key yet', '#5f5f5f'];
  return (
    <>
      <div className="min-h-[64px] py-[12px] px-[16px] flex items-center gap-[12px]">
        <AgentMark provider={provider.id} size={20} on={mine.ready} />
        <div className="flex-1 min-w-0">
          <p className="text-[14px] leading-[20px] font-medium">{provider.name}</p>
          <p className="text-[12px] leading-[18px] text-muted text-pretty">{key.billing}</p>
        </div>
        <span className="flex-none flex items-center gap-[8px] text-[13px] text-text-2 whitespace-nowrap"><span className="w-[7px] h-[7px] rounded-full" style={{ background: color }} />{state}</span>
        {file && (
          <button onClick={() => ui.askKey(open ? '' : provider.id)} aria-expanded={open} aria-label={(open ? 'Close' : mine.ready ? 'Change the key' : 'Add key') + ': ' + provider.name} className={QUIET + ' flex-none w-[76px] justify-center'}>
            {open ? 'Close' : mine.ready ? 'Change' : 'Add key'}
          </button>
        )}
      </div>
      <Fold open={open}><KeySteps key={mine.auth + mine.ready} site={site} provider={provider} mine={mine} /></Fold>
    </>
  );
}

/** How the key gets into the repository. It never goes through Pass. */
function KeySteps({ site, provider, mine }: { site: ApiSite; provider: Provider; mine: ApiSiteKey }) {
  const error = useWorkspace((s) => s.agentError);
  const { status, start } = useAction();
  const [auth, setAuth] = useState(mine.auth);
  const key = provider.keys.find((k) => k.auth === auth) ?? provider.keys[0];
  const it = keyWord(key.auth);
  const confirm = () => {
    ui.askKey(provider.id); // it stays open until the result has been seen
    // What the answer changes on screen is shown together with the result.
    void start(async () => { if (!(await api?.askAgent({ provider: provider.id, auth: key.auth }))) throw FAILED; }, (ok) => { if (ok) ui.askKey(''); });
  };
  return (
    <div className="pb-[20px] pl-[48px] pr-[16px] flex flex-col items-start gap-[16px] text-[14px] leading-[20px] text-muted">
      {mine.problem && key.auth === mine.auth && (
        <p className="text-warn">
          {mine.problem === 'missing'
            ? <>The last run found no {it} under this name in the repository’s secrets.</>
            : <>{provider.name} didn’t accept the {it} on the last run. It may have expired or been copied incompletely. Create a new one and replace the old one.</>}
        </p>
      )}
      {provider.keys.length > 1 && (
        <div className="flex flex-col gap-[8px]">
          <div role="radiogroup" aria-label={'How ' + provider.name + ' is paid for'} className="self-start flex p-[3px] rounded-[9px] bg-surface-2">
            {provider.keys.map((k) => (
              <button key={k.auth} role="radio" aria-checked={k.auth === key.auth} onClick={() => setAuth(k.auth)} className={'ease h-[28px] px-[12px] rounded-[7px] border-0 text-[13px] ' + (k.auth === key.auth ? 'bg-line text-text' : 'bg-transparent text-muted hover:text-text')}>{k.name}</button>
            ))}
          </div>
          <p className="text-[13px]">{key.billing}. If the repository has both secrets, only this one is used.</p>
        </div>
      )}
      <ol className="m-0 p-0 list-none flex flex-col gap-[12px]">
        <Step n={1}>
          {key.auth === 'subscription'
            ? <>Run <Code>claude setup-token</Code> in your terminal and approve it in the browser. It needs a paid Claude plan, and the token works for a year.</>
            : <>Create an API key{key.get_url ? <>: <Out href={key.get_url}>{key.get_url.replace(/^https:\/\//, '')}</Out></> : '.'}</>}
        </Step>
        <Step n={2}>Save the {it} on GitHub under the name <Code>{key.secret}</Code> <Out href={secretsOf(site.repo)}>Open repository secrets</Out></Step>
      </ol>
      {key.note && <p className="flex gap-[8px]"><Warn size={14} className="flex-none mt-[3px] text-warn" /><span>{key.note}</span></p>}
      <p className="text-text-2">Never paste the {it} into Pass, not even in the chat. Pass doesn’t need it and will never ask for it.</p>
      <ActionButton status={status} onClick={confirm} busy="Saving…" done="Got it" failed="Not saved">I’ve added it</ActionButton>
      {error && <p role="alert" className="text-danger">{error}</p>}
    </div>
  );
}

const Step = ({ n, children }: { n: number; children: ReactNode }) => (
  <li className="flex gap-[12px]">
    <span className="mono w-[20px] h-[20px] flex-none rounded-full border border-line grid place-items-center text-[11px]">{n}</span>
    <span className="min-w-0">{children}</span>
  </li>
);
