import { SITE } from '../config';
import type { CheckItem } from './types';

export const CHECK_NAMES = ['Build', 'Accessibility', 'Mobile layout', 'Performance'] as const;

export const idleChecks = (): CheckItem[] =>
  CHECK_NAMES.map((name) => ({ name, detail: '—', status: 'idle' }));

export const SITES = [
  { id: 'site-1', name: SITE.name, initial: 'S', active: true },
  { id: 'site-2', name: 'Site', initial: 'S', active: false },
  { id: 'site-3', name: 'Site', initial: 'S', active: false },
];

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
