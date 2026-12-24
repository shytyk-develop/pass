import type { CheckItem } from './types';

export const CHECK_NAMES = ['Build', 'Accessibility', 'Mobile layout', 'Performance'] as const;

export const idleChecks = (): CheckItem[] =>
  CHECK_NAMES.map((name) => ({ name, detail: '—', status: 'idle' }));

/** Log lines written by an agent rather than by Pass. */
export const isAgent = (src: string) => src === 'claude' || src.startsWith('agent-');

export const AGENTS = ['agent-1', 'agent-2'];

export const SRC_COLOR: Record<string, string> = {
  pass: 'var(--text)',
  review: 'var(--muted)',
  build: 'var(--subtle)',
  checks: 'var(--subtle)',
  deploy: 'var(--ok)',
  claude: '#d4d4d4',
  'agent-1': '#d4d4d4',
  'agent-2': '#8a8a8a',
  'agent-3': '#5e5e5e',
};
