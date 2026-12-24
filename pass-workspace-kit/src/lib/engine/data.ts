import { ENGINE } from '../config';
import type { CheckItem } from './types';

export const CHECK_NAMES = ['Build', 'Accessibility', 'Mobile layout', 'Performance'] as const;

export const idleChecks = (): CheckItem[] =>
  CHECK_NAMES.map((name) => ({ name, detail: '—', status: 'idle' }));

export type Example = { icon: 'pencil' | 'moon' | 'clock' | 'palette' | 'tag' | 'dock'; label: string; prompt: string };

/** Requests offered on the empty screen: `label` is on the button, `prompt` is what gets sent. */
const MOCK_EXAMPLES: Example[] = [
  // Each one plays a scripted scenario, picked by its words.
  { icon: 'pencil', label: 'Add a Book a table button', prompt: 'Add a Book a table button' },
  { icon: 'moon', label: 'Make the header dark', prompt: 'Make the header dark' },
  { icon: 'clock', label: 'Add our opening hours', prompt: 'Add our opening hours' },
];

/** Written for the product page at demopass.vercel.app. */
const PRODUCT_EXAMPLES: Example[] = [
  {
    icon: 'palette', label: 'Try colors in the hero',
    prompt: 'Let visitors try the product colors right in the hero. Add color swatches under the laptop and phone, and recolor the whole scene when one is picked. Use the same finishes as in the configurator.',
  },
  {
    icon: 'tag', label: 'Add a promo code field',
    prompt: 'Add a promo code field to the configurator. The code LAUNCH10 takes 10% off: show the discount on its own line and update the total. For a wrong code, show a short friendly error.',
  },
  {
    icon: 'dock', label: 'Add a buy bar on scroll',
    prompt: 'Add a slim buy bar fixed to the bottom of the screen, with the product name, the starting price and a Buy button. Slide it in once the hero is scrolled away, and hide it while the configurator is on screen.',
  },
];

const SITE_EXAMPLES: Example[] = [
  { icon: 'pencil', label: 'Rewrite the headline', prompt: 'Rewrite the main headline so that it says in one short sentence what we offer. Keep the style.' },
  { icon: 'moon', label: 'Make the header dark', prompt: 'Make the header dark with light text. Keep the contrast readable.' },
  { icon: 'clock', label: 'Add opening hours', prompt: 'Add a small block with our opening hours above the footer: Monday to Friday, 9:00 to 18:00.' },
];

export const examplesFor = (host: string) =>
  ENGINE === 'mock' ? MOCK_EXAMPLES : host === 'demopass.vercel.app' ? PRODUCT_EXAMPLES : SITE_EXAMPLES;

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

/** Logs tab: one hue per source. Red and amber are left to errors and warnings. */
export const LOG_COLOR: Record<string, string> = {
  pass: '#ededed',
  review: '#8b93ff',
  build: '#4cc9e0',
  checks: '#5eead4',
  deploy: 'var(--ok)',
  claude: '#c58af9',
  'agent-1': '#c58af9',
  'agent-2': '#ff7eb6',
  'agent-3': '#f0a6ff',
};
