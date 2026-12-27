// The bar under the preview: six cells, five in the demo, each with one short line on how things stand.
import { ENGINE } from '../config';
import type { ApiAgent } from '../engine/client';
import type { LogLine, Panel, WorkspaceState } from '../engine/types';
import { plural } from '../format';
import { hasFile, keyWord, missing, providerOf, siteKey } from '../models';
import type { Track } from './activity';
import type { Derived } from './derive';
import { requestLogs } from './logs';
import { pathView, type Path, type PathStep } from './path';

/** `you`: it is the person's turn. `stream`: lines are coming in. */
export type CellState = 'idle' | 'run' | 'stream' | 'you' | 'ok' | 'warn' | 'bad';
export type Cell = {
  key: Panel; label: string; /** For a narrow panel. */ short: string;
  state: CellState; value: string; /** Shows how long it has been running. */ clock?: Track;
  /** The stage the request is at now. */ active: boolean;
};
type Said = Pick<Cell, 'state' | 'value' | 'clock'>;

const STATE: Record<Exclude<PathStep['state'], 'stop'>, CellState> = { wait: 'idle', run: 'run', you: 'you', done: 'ok' };
const said = (step: PathStep): Said => ({
  state: step.state !== 'stop' ? STATE[step.state] : step.value === 'Failed' ? 'bad' : 'warn', value: step.value, clock: step.clock,
});

const SETUP: Record<Exclude<ApiAgent['state'], 'ready' | 'needs_token'>, string> = {
  not_connected: 'Enable it', changed: 'File changed', blocked: 'Blocked by GitHub',
};

function agentCell(s: WorkspaceState, path: Path | null): Said {
  const running = path?.agent.state === 'run';
  if (ENGINE === 'api' && !running) {
    if (!s.siteId) return { state: 'idle', value: 'No site' };
    if (!s.agent) return s.agentError ? { state: 'bad', value: 'No answer' } : { state: 'run', value: 'Checking' };
    if (!hasFile(s.agent)) return { state: 'warn', value: SETUP[s.agent.state as keyof typeof SETUP] };
    if (missing(s.agent, s.choice.provider)) {
      // The chosen one can't work. Another one may, but that is for the person to say.
      const mine = siteKey(s.agent, s.choice.provider);
      const it = keyWord(mine?.auth);
      if (mine?.problem) return { state: 'bad', value: mine.problem === 'missing' ? 'No ' + it + ' found' : 'Bad ' + it };
      return { state: 'warn', value: s.agent.state === 'ready' ? 'No ' + (providerOf(s.catalogue, s.choice.provider)?.name ?? '') + ' ' + it : 'Add a key' };
    }
  }
  return path && path.agent.state !== 'done' ? said(path.agent) : { state: 'ok', value: 'Ready' };
}

function deploysCell(s: WorkspaceState, d: Derived, path: Path | null): Said {
  if (s.shipping) return { state: 'run', value: s.restore ? 'Going back' : 'Publishing' };
  if (s.restore?.error) return { state: 'bad', value: 'Not restored' };
  if (path?.shipReason) return { state: 'bad', value: 'Not published' };
  if (d.reviewing) return { state: 'you', value: 'Waiting for approval' };
  if (s.deployments[0]) return { state: 'ok', value: 'v' + s.deployments[0].v + ' · Live now' };
  return { state: 'idle', value: 'None yet' };
}

function logsCell(s: WorkspaceState, d: Derived): Said {
  const lines = requestLogs(s).filter((e): e is LogLine => !e.group);
  const errors = s.stopped ? lines.filter((e) => e.lvl === 'error').length : 0;
  if (errors) return { state: 'bad', value: plural(errors, 'error') };
  return { state: d.busy ? 'stream' : 'idle', value: lines.length ? plural(lines.length, 'line') : 'No lines' };
}

/** What AI search makes of the live site. It has nothing to do with the request on screen. */
function geoCell(s: WorkspaceState): Said {
  if (!s.siteId) return { state: 'idle', value: 'No site' };
  if (!s.geo) return s.geoError ? { state: 'bad', value: 'No answer' } : { state: 'idle', value: 'Loading' };
  const { address, running, scan, review, run } = s.geo;
  if (run?.status === 'running') return { state: 'run', value: run.stopping ? 'Stopping' : 'Auditing' };
  if (running) return { state: 'run', value: 'Checking' };
  if (!address) return { state: 'idle', value: 'No address' };
  const states = [...(review?.findings ?? []), ...(scan?.findings ?? [])].map((f) => f.state);
  const open = states.filter((state) => state === 'open').length;
  if (open) return { state: 'warn', value: open + ' to fix' };
  if (states.includes('working')) return { state: 'run', value: 'Fixing' };
  if (states.includes('shipping')) return { state: 'run', value: 'Going live' };
  if (states.includes('draft')) return { state: 'idle', value: 'In a draft' };
  if (states.includes('merged')) return { state: 'warn', value: 'Not live yet' };
  if (states.length) return { state: 'idle', value: 'Not rechecked' };
  if (run?.can_retry) return run.status === 'stopped' ? { state: 'idle', value: 'Stopped' } : { state: 'warn', value: 'Not finished' };
  if (!scan) return { state: 'idle', value: 'Not checked' };
  const unknown = scan.checks.filter((c) => c.status === 'unknown').length;
  if (unknown === scan.checks.length) return { state: 'warn', value: 'Not opened' };
  return unknown ? { state: 'warn', value: unknown + ' unclear' } : { state: 'ok', value: 'All clear' };
}

export function dockView(s: WorkspaceState, d: Derived): Cell[] {
  const path = pathView(s, d);
  // Nothing is known about a request before it has come, and nothing is claimed.
  const unknown: Said | null = s.turning ? { state: 'idle', value: 'Loading' } : s.load === 'ready' ? null : s.load === 'loading' ? { state: 'idle', value: 'Loading' } : { state: 'bad', value: 'Not loaded' };
  const [changes, preview] = [path?.changes, path?.preview].map((step): Said => (step && step.value !== 'None' ? said(step) : { state: 'idle', value: '' }));
  const stage: Panel | undefined = !path || unknown ? undefined
    : (['agent', 'changes', 'preview'] as const).find((k) => ['run', 'you'].includes(path[k].state)) ?? (['run', 'you'].includes(path.live.state) ? 'deploys' : undefined);
  const cell = (key: Panel, label: string, short: string, what: Said): Cell => ({ key, label, short, active: stage === key, ...what });
  const agents = ENGINE === 'mock' ? 'Agents' : 'Agent';
  return [
    cell('agent', agents, agents, (s.siteId && !s.turning) || ENGINE === 'mock' || !unknown ? agentCell(s, path) : unknown),
    cell('changes', 'Changes', 'Changes', unknown ?? { ...changes, value: changes.value || 'No changes' }),
    cell('preview', 'Preview', 'Preview', unknown ?? { ...preview, value: preview.value || 'No draft' }),
    cell('deploys', 'Deployments', 'Deploys', unknown && (s.turning || !s.deployments.length) ? unknown : deploysCell(s, d, path)),
    cell('logs', 'Logs', 'Logs', unknown ?? logsCell(s, d)),
    // The demo has no backend that could open a site.
    ...(ENGINE === 'api' ? [cell('geo', 'GEO', 'GEO', s.turning ? { state: 'idle', value: 'Loading' } : geoCell(s))] : []),
  ];
}
