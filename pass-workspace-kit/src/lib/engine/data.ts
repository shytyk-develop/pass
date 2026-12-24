import type { CheckItem } from './types';

export const CHECK_NAMES = ['Build', 'Accessibility', 'Mobile layout', 'Performance'] as const;

export const idleChecks = (): CheckItem[] =>
  CHECK_NAMES.map((name) => ({ name, detail: '—', status: 'idle' }));

/** Log lines written by an agent rather than by Pass. */
const OTHERS = new Set(['pass', 'review', 'build', 'checks', 'deploy', 'all', 'agents']);
export const isAgent = (src: string) => !OTHERS.has(src);
/** An agent of the demo, or of the time before Claude: its steps say it all. */
export const isScripted = (agent: string) => agent.startsWith('agent-');

const WHO: Record<string, string> = { checks: 'Checks', deploy: 'Hosting' };
/** codex: “Codex”. agent-1: “Agent 1”. */
export const whoOf = (src: string) => WHO[src] ?? (src.charAt(0).toUpperCase() + src.slice(1)).replace(/^Agent-/, 'Agent ');

export const AGENTS = ['agent-1', 'agent-2'];

export const SRC_COLOR: Record<string, string> = {
  pass: 'var(--text)',
  review: 'var(--muted)',
  build: 'var(--subtle)',
  checks: 'var(--subtle)',
  deploy: 'var(--ok)',
  'agent-1': '#d4d4d4',
  'agent-2': '#8a8a8a',
  'agent-3': '#5e5e5e',
};
