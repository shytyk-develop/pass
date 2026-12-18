import { ENGINE, SITE } from '../config';
import { MOCK_SITES } from './mock-data';
import type { CheckItem } from './types';

export const CHECK_NAMES = ['Build', 'Accessibility', 'Mobile layout', 'Performance'] as const;

export const idleChecks = (): CheckItem[] =>
  CHECK_NAMES.map((name) => ({ name, detail: '—', status: 'idle' }));

export const SITES = ENGINE === 'mock' ? MOCK_SITES : [
  { id: 'site-1', name: SITE.name, initial: SITE.name.charAt(0).toUpperCase() || 'S', active: true },
];

/** Requests offered on the empty screen; in mock mode each one plays a scripted scenario. */
export const EXAMPLES = ['Add a Book a table button', 'Make the header dark', 'Add our opening hours'] as const;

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
