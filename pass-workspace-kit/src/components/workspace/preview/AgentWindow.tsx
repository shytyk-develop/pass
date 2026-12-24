'use client';
import { useState, type ReactNode } from 'react';
import { FAILED, useAction, type ActionStatus } from '@/lib/action';
import { ENGINE } from '@/lib/config';
import type { AgentStep } from '@/lib/engine/api';
import type { ApiAgent, ApiSite } from '@/lib/engine/client';
import { agentName, hasFile, missing } from '@/lib/models';
import { useNow } from '@/lib/now';
import { api, useWorkspace } from '@/lib/store';
import { useView } from '@/lib/view';
import { elapsed } from '@/lib/view/activity';
import { pathView } from '@/lib/view/path';
import { ActionButton } from '../ActionButton';
import { AgentMark, GitHubMark, markColor, Warn } from '../icons';
import { Swap } from '../Swap';
import { time, Timeline } from './Timeline';
import { Centered, Empty } from './Empty';
import { Code, ProviderKeys } from './ProviderKeys';
import { Out, QUIET, Scroll, Title } from './WindowParts';

type Setup = Exclude<ApiAgent['state'], 'ready' | 'needs_token'>;
const STATE: Record<Setup, string> = {
  not_connected: 'The agent is not enabled yet', changed: 'The workflow file was changed', blocked: 'GitHub didn’t let Pass in',
};

/** All who can work here, side by side. The demo's agents have no logo of their own. */
function Marks({ on = true }: { on?: boolean }) {
  const providers = useWorkspace((s) => s.catalogue?.providers);
  return <span className="flex items-center gap-[20px]">{(providers ?? [{ id: 'claude' }]).map((p) => <AgentMark key={p.id} provider={p.id} size={providers ? 32 : 56} on={on} />)}</span>;
}

/** How the agents are doing: what the last run took, whose key is there, or what is left to set up before one can work. */
export function AgentWindow() {
  const site = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId));
  const agent = useWorkspace((s) => s.agent);
  const waits = useWorkspace((s) => s.agentError);
  const chosen = useWorkspace((s) => s.choice.provider);
  const name = useWorkspace((s) => agentName(s.catalogue, s.choice.provider));
  const path = useView(pathView);
  if (ENGINE === 'api' && !site) return <Empty picture={{ logo: <Marks on={false} /> }} title="No site yet">Connect a site first</Empty>;
  const running = path?.agent.state === 'run';
  const seen = site && agent?.public && (
    <p className="flex gap-[8px] text-[13px] leading-[20px] text-muted"><Warn size={14} className="flex-none mt-[3px] text-warn" /><span><span className="text-text">{site.repo}</span> is public: anyone can read your tasks and the logs of the runs</span></p>
  );
  const keys = site && agent && <ProviderKeys key={site.id} site={site} agent={agent} />;
  // A run that goes on says it all; what is wrong with the setup matters before and after it.
  if (site && !running && (!agent || !hasFile(agent))) {
    const rest = { below: <div className="flex flex-col gap-[24px]">{keys}{path?.bars && <Run site={site} below />}</div>, foot: seen };
    return agent ? <AgentSetup key={site.id} site={site} {...rest} /> : <Looking error={waits} {...rest} />;
  }
  if (site && !running && agent?.state === 'needs_token') {
    return (
      <Scroll>
        <div className="pr-[44px]">
          <Title>{agent.providers.some((p) => p.problem) ? 'The key did not work' : 'Add a key'}</Title>
          <p className="mt-[4px] mb-[24px] text-[14px] leading-[20px] text-muted">One provider is enough. The key stays in the secrets of <Out href={'https://github.com/' + site.repo}>{site.repo}</Out></p>
        </div>
        {keys}
        {path?.bars && <Run site={site} below />}
        {seen && <div className="mt-auto pt-[32px]">{seen}</div>}
      </Scroll>
    );
  }
  if (!path) {
    // Another one may be ready, but the next message is for this one.
    const title = ENGINE === 'mock' ? 'The agents are ready' : missing(agent, chosen) ? name + ' has no key yet' : name + ' is ready';
    if (!site) return <Empty picture={{ logo: <Marks /> }} title={title}>Send a request first</Empty>;
    return (
      <Scroll>
        <div className="flex items-center gap-[14px]">
          <span className="relative flex-none top-[1.5px]"><AgentMark provider={chosen} on={!missing(agent, chosen)} /></span>
          <div className="flex-1 min-w-0 pr-[32px]">
            <Title>{title}</Title>
            <p className="mt-[4px] text-[14px] leading-[20px] text-muted">Works in <Out href={'https://github.com/' + site.repo}>{site.repo}</Out></p>
          </div>
        </div>
        <div className="mt-[24px]">{keys}</div>
        <p className="mt-[16px]"><AllRuns site={site} first /></p>
        {seen && <div className="mt-auto pt-[32px]">{seen}</div>}
      </Scroll>
    );
  }
  return (
    <Scroll>
      <Run site={site} below={false} />
      {keys && <div className="mt-[32px]">{keys}</div>}
      {seen && <div className="mt-auto pt-[32px]">{seen}</div>}
    </Scroll>
  );
}

/** What else the window has while Pass's file is missing. */
type Rest = { below?: ReactNode; foot?: ReactNode };

const AllRuns = ({ site, first }: { site: ApiSite; first: boolean }) => (
  <a href={'https://github.com/' + site.repo + '/actions'} target="_blank" rel="noopener noreferrer" className={QUIET}>{first && <GitHubMark size={14} />}All runs</a>
);

function Looking({ error, ...rest }: { error: string } & Rest) {
  const { status, start } = useAction();
  const look = () => void start(async () => { if (!(await api?.askAgent())) throw FAILED; });
  return (
    <Empty
      picture={{ logo: <Marks on={false} /> }} title={<Swap text={error ? 'The repository did not answer' : 'Looking at the repository'} glow={!error} />}
      action={error && <ActionButton look="plain" status={status} onClick={look} busy="Looking…" done="Found it" failed="No answer">Try again</ActionButton>} {...rest}
    >
      {error && <p role="alert">{error}</p>}
    </Empty>
  );
}

/** `below`: the setup has the word, and this is only what the last run took. */
function Run({ site, below }: { site?: ApiSite; below: boolean }) {
  const path = useView(pathView);
  const agent = path?.agent;
  const worker = useWorkspace((s) => s.worker);
  const who = useWorkspace((s) => agentName(s.catalogue, s.worker));
  const running = agent?.state === 'run';
  const now = useNow(running || !!path?.bars?.some((b) => b.to === null));
  // The whole of what the timeline shows, once there is nothing more to come.
  const ends = path?.bars?.map((b) => b.to ?? 0);
  const whole = ends?.every(Boolean) ? time(Math.max(...ends) - Math.min(...(path?.bars ?? []).map((b) => b.from))) : undefined;
  const took = agent?.clock ? elapsed(agent.clock, now) : path?.bars ? whole : path?.time;
  const name = ENGINE === 'mock' ? 'The agents' : who;
  const title = !agent ? '' : running ? (agent.value === 'Working' ? (ENGINE === 'mock' ? 'The agents are working' : who + ' is working') : agent.value)
      : agent.state === 'you' ? name + (ENGINE === 'mock' ? ' have' : ' has') + ' a question' : agent.state === 'stop' ? (agent.value === 'Failed' ? 'The run failed' : 'The run was stopped') : 'Done';
  const broke = [path?.agent, path?.preview].some((x) => x?.state === 'stop' && x.value === 'Failed');
  const note = agent?.state === 'you' ? 'Answer it in the chat' : agent?.state === 'stop' && path?.reason ? <span className="text-text-2 [overflow-wrap:anywhere]">{path.reason}</span>
    : (path?.by || site) && <>{path?.by}{path?.by && site && ' in '}{site && <Out href={'https://github.com/' + site.repo}>{site.repo}</Out>}</>;
  return (
    <>
      {!below && (
        <div className="flex items-center gap-[14px]">
          {/* Letters sit a little below the middle of their line. */}
          <span className="relative flex-none top-[1.5px]"><AgentMark provider={worker} /></span>
          <div className="flex-1 min-w-0 pr-[32px]">
            <Title><span className="flex flex-wrap items-baseline gap-x-[10px]"><Swap text={title} />{took && <span className="font-normal text-muted tabular-nums">{agent?.state === 'done' ? 'in ' + took : took}</span>}</span></Title>
            {note && <p className="mt-[4px] text-[14px] leading-[20px] text-muted">{note}</p>}
          </div>
        </div>
      )}
      {path?.bars && <div className={'mt-[24px]' + (below ? ' pt-[24px] border-t border-line-soft' : '')}><Timeline bars={path.bars} now={now} broke={broke} color={markColor(worker)} wide={ENGINE === 'mock'} /></div>}
      {!below && site && (
        <p className="mt-[16px] flex flex-wrap gap-[8px]">
          {path?.run && <a href={path.run} target="_blank" rel="noopener noreferrer" className={QUIET}><GitHubMark size={14} />This run</a>}
          <AllRuns site={site} first={!path?.run} />
        </p>
      )}
    </>
  );
}

/** What is left to do before an agent can work in the site's GitHub Actions. */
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
      if (!got || !hasFile(got)) throw FAILED; // the card says why
    }, () => setHeld(null));
  };
  if (!agent || hasFile(agent)) return null;
  const logo = <Marks on={status === 'done'} />;
  const title = <Swap text={STATE[agent.state as Setup]} />;
  const steps = (
    <>
      <div key={agent.state} className={(status === 'done' ? 'leaves ' : agent.state === first ? '' : 'rise ') + 'w-full flex flex-col items-center gap-[16px] text-center text-pretty'}>
        <Body agent={agent} repo={site.repo} status={status} act={act} />
      </div>
      {error && <p role="alert" className="rise text-center text-danger">{error}</p>}
    </>
  );
  return <Centered logo={logo} title={title} {...rest}>{steps}</Centered>;
}

function Body({ agent, repo, status, act }: { agent: ApiAgent; repo: string; status: ActionStatus; act: (what: AgentStep) => void }) {
  const pull = agent.pr_url && <Out href={agent.pr_url}>pull request #{agent.pr_number}</Out>;
  if (agent.state === 'not_connected') {
    return (
      <>
        <p>Pass adds one file to {repo}</p>
        <ActionButton status={status} onClick={() => act('enable')} busy="Enabling…" done="Enabled" failed="Not enabled">Enable the agent</ActionButton>
      </>
    );
  }
  if (agent.state === 'changed') {
    return (
      <>
        <p>
          The workflow file <Code>.github/workflows/pass-agent.yml</Code> in {repo} differs from Pass’s version, so no agent
          runs here. Replace it? The changes made to that file will be lost.
        </p>
        {pull && <Held agent={agent} pull={pull} />}
        <ActionButton status={status} onClick={() => act('replace')} busy="Replacing…" done="Replaced" failed="Not replaced">Replace with Pass’s version</ActionButton>
      </>
    );
  }
  return (
    <>
      <Held agent={agent} pull={pull} />
      <ActionButton status={status} onClick={() => act('enable')} busy="Trying…" done="Enabled" failed="Still blocked">Try again</ActionButton>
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
