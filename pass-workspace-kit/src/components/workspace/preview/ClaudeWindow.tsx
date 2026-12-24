'use client';
import { useState, type ReactNode } from 'react';
import { FAILED, useAction, type ActionStatus } from '@/lib/action';
import { ENGINE } from '@/lib/config';
import type { AgentStep } from '@/lib/engine/api';
import type { ApiAgent, ApiSite } from '@/lib/engine/client';
import { useNow } from '@/lib/now';
import { api, useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { elapsed } from '@/lib/view/activity';
import { pathView } from '@/lib/view/path';
import { ActionButton } from '../ActionButton';
import { ClaudeMark, GitHubMark, Warn } from '../icons';
import { Swap } from '../Swap';
import { time, Timeline } from './Timeline';
import { Centered, Empty } from './Empty';
import { Out, QUIET, Scroll, Title } from './WindowParts';

type Setup = Exclude<ApiAgent['state'], 'ready'>;
const STATE: Record<Setup, string> = {
  not_connected: 'Claude is not connected yet', changed: 'The workflow file was changed', blocked: 'GitHub didn’t let Pass in', needs_token: 'Add your token',
};

/** How Claude is doing: what the last run took, or what is left to set up before it can work. */
export function ClaudeWindow() {
  const site = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId));
  const agent = useWorkspace((s) => s.agent);
  const waits = useWorkspace((s) => s.agentError);
  const path = useView(pathView);
  if (ENGINE === 'api' && !site) return <Empty picture={{ logo: <ClaudeMark size={56} on={false} /> }} title="No site yet">Connect a site first</Empty>;
  const running = path?.claude.state === 'run';
  // A run that goes on says it all; what is wrong with the setup matters before and after it.
  const setup = !!site && !running && agent?.state !== 'ready';
  const seen = site && agent?.public && (
    <p className="flex gap-[8px] text-[13px] leading-[20px] text-muted"><Warn size={14} className="flex-none mt-[3px] text-warn" /><span><span className="text-text">{site.repo}</span> is public: anyone can read your tasks and the logs of the runs</span></p>
  );
  if (setup) {
    const rest = { below: path?.bars && <Run site={site} below />, foot: seen };
    return agent ? <AgentSetup key={site.id} site={site} {...rest} /> : <Looking error={waits} {...rest} />;
  }
  if (!path) {
    return (
      <Empty picture={{ logo: <ClaudeMark size={56} /> }} title={ENGINE === 'mock' ? 'The agents are ready' : 'Claude is ready'} action={site && <AllRuns site={site} first />} foot={seen}>
        {site ? <>Works in <Out href={'https://github.com/' + site.repo}>{site.repo}</Out></> : 'Send a request first'}
      </Empty>
    );
  }
  return (
    <Scroll>
      <Run site={site} below={false} />
      {seen && <div className="mt-auto pt-[32px]">{seen}</div>}
    </Scroll>
  );
}

/** What else the window has when Claude is not ready yet. */
type Rest = { below?: ReactNode; foot?: ReactNode };

const AllRuns = ({ site, first }: { site: ApiSite; first: boolean }) => (
  <a href={'https://github.com/' + site.repo + '/actions'} target="_blank" rel="noopener noreferrer" className={QUIET}>{first && <GitHubMark size={14} />}All runs</a>
);

function Looking({ error, ...rest }: { error: string } & Rest) {
  const { status, start } = useAction();
  const look = () => void start(async () => { if (!(await api?.askAgent())) throw FAILED; });
  return (
    <Empty
      picture={{ logo: <ClaudeMark size={56} on={false} /> }} title={<Swap text={error ? 'The repository did not answer' : 'Looking at the repository'} glow={!error} />}
      action={error && <ActionButton look="plain" status={status} onClick={look} busy="Looking…" done="Found it" failed="No answer">Try again</ActionButton>} {...rest}
    >
      {error && <p role="alert">{error}</p>}
    </Empty>
  );
}

/** `below`: the setup has the word, and this is only what the last run took. */
function Run({ site, below }: { site?: ApiSite; below: boolean }) {
  const path = useView(pathView);
  const claude = path?.claude;
  const running = claude?.state === 'run';
  const now = useNow(running || !!path?.bars?.some((b) => b.to === null));
  // The whole of what the timeline shows, once there is nothing more to come.
  const ends = path?.bars?.map((b) => b.to ?? 0);
  const whole = ends?.every(Boolean) ? time(Math.max(...ends) - Math.min(...(path?.bars ?? []).map((b) => b.from))) : undefined;
  const took = claude?.clock ? elapsed(claude.clock, now) : path?.bars ? whole : path?.time;
  const name = ENGINE === 'mock' ? 'The agents' : 'Claude';
  const title = !claude ? '' : running ? (claude.value === 'Working' ? (ENGINE === 'mock' ? 'The agents are working' : 'Claude is working') : claude.value)
      : claude.state === 'you' ? name + (ENGINE === 'mock' ? ' have' : ' has') + ' a question' : claude.state === 'stop' ? (claude.value === 'Failed' ? 'The run failed' : 'The run was stopped') : 'Done';
  const broke = [path?.claude, path?.preview].some((x) => x?.state === 'stop' && x.value === 'Failed');
  const note = claude?.state === 'you' ? 'Answer it in the chat' : claude?.state === 'stop' && path?.reason ? <span className="text-text-2 [overflow-wrap:anywhere]">{path.reason}</span>
    : (path?.model || site) && <>{path?.model}{path?.model && site && ' in '}{site && <Out href={'https://github.com/' + site.repo}>{site.repo}</Out>}</>;
  return (
    <>
      {!below && (
        <div className="flex items-center gap-[14px]">
          {/* Letters sit a little below the middle of their line. */}
          <span className="relative flex-none top-[1.5px]"><ClaudeMark /></span>
          <div className="flex-1 min-w-0 pr-[32px]">
            <Title><span className="flex flex-wrap items-baseline gap-x-[10px]"><Swap text={title} />{took && <span className="font-normal text-muted tabular-nums">{claude?.state === 'done' ? 'in ' + took : took}</span>}</span></Title>
            {note && <p className="mt-[4px] text-[14px] leading-[20px] text-muted">{note}</p>}
          </div>
        </div>
      )}
      {path?.bars && <div className={'mt-[24px]' + (below ? ' pt-[24px] border-t border-line-soft' : '')}><Timeline bars={path.bars} now={now} broke={broke} wide={ENGINE === 'mock'} /></div>}
      {!below && site && (
        <p className="mt-[16px] flex flex-wrap gap-[8px]">
          {path?.run && <a href={path.run} target="_blank" rel="noopener noreferrer" className={QUIET}><GitHubMark size={14} />This run</a>}
          <AllRuns site={site} first={!path?.run} />
        </p>
      )}
    </>
  );
}

/** What is left to do before Claude can work in the site's GitHub Actions. */
function AgentSetup({ site, ...rest }: { site: ApiSite } & Rest) {
  const now = useWorkspace((s) => s.agent);
  const error = useWorkspace((s) => s.agentError);
  const { status, start } = useAction();
  const [first] = useState(now?.state);
  // The answer usually brings the next step, without this button. The step before stays until the result has been seen.
  const [held, setHeld] = useState<ApiAgent | null>(null);
  const agent = held ?? now;
  const act = (what: AgentStep) => {
    setHeld(now);
    void start(async () => {
      const got = await api?.askAgent(what);
      if (!got || (got.state !== 'ready' && got.state !== 'needs_token')) throw FAILED; // the card says why
    }, () => setHeld(null));
  };
  if (!agent || agent.state === 'ready') return null;
  const word = agent.secret_name === 'ANTHROPIC_API_KEY' ? 'key' : 'token';
  const logo = <ClaudeMark size={56} on={status === 'done'} />;
  const title = <Swap text={agent.state === 'needs_token' ? (agent.problem ? 'The ' + word + ' did not work' : 'Add your ' + word) : STATE[agent.state]} />;
  const steps = (
    <>
      <div key={agent.state} className={(status === 'done' ? 'leaves ' : agent.state === first ? '' : 'rise ') + 'w-full flex flex-col items-center gap-[16px] text-center text-pretty'}>
        <Body agent={agent} repo={site.repo} status={status} act={act} />
      </div>
      {error && <p role="alert" className="rise text-center text-danger">{error}</p>}
    </>
  );
  // One line and a button stand like in the other windows; the rest is longer.
  return agent.state === 'not_connected' ? <Empty picture={{ logo }} title={title} action={steps} {...rest} /> : <Centered logo={logo} title={title} {...rest}>{steps}</Centered>;
}

function Body({ agent, repo, status, act }: { agent: ApiAgent; repo: string; status: ActionStatus; act: (what: AgentStep) => void }) {
  const pull = agent.pr_url && <Out href={agent.pr_url}>pull request #{agent.pr_number}</Out>;
  if (agent.state === 'not_connected') {
    return (
      <>
        <p>Pass adds one file to {repo}</p>
        <ActionButton status={status} onClick={() => act('enable')} busy="Enabling…" done="Enabled" failed="Not enabled">Enable Claude</ActionButton>
      </>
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
        <ActionButton status={status} onClick={() => act('replace')} busy="Replacing…" done="Replaced" failed="Not replaced">Replace with Pass’s version</ActionButton>
      </>
    );
  }
  if (agent.state === 'blocked') {
    return (
      <>
        <Held agent={agent} pull={pull} />
        <ActionButton status={status} onClick={() => act('enable')} busy="Trying…" done="Enabled" failed="Still blocked">Try again</ActionButton>
      </>
    );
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
      <ol className="m-0 mt-[8px] p-0 list-none text-left flex flex-col gap-[12px]">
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
      <ActionButton status={status} onClick={() => act('confirm')} busy="Saving…" done="Got it" failed="Not saved">I’ve added it</ActionButton>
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

const Code = ({ children }: { children: ReactNode }) => (
  <code className="mono px-[6px] py-[2px] rounded-[5px] box-decoration-clone bg-surface-2 text-text text-[12px] [overflow-wrap:anywhere] select-all">{children}</code>
);

const Step = ({ n, children }: { n: number; children: ReactNode }) => (
  <li className="flex gap-[12px]">
    <span className="mono w-[20px] h-[20px] flex-none rounded-full border border-line grid place-items-center text-[11px]">{n}</span>
    <span className="min-w-0">{children}</span>
  </li>
);
