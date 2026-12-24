/**
 * Which engine drives the screen: `api` talks to the Pass API (backend/), `mock` plays the scripted
 * Café Linde demo. NEXT_PUBLIC_ENGINE decides; next.config.ts fills it in when it is not set.
 */
export const ENGINE: 'api' | 'mock' = process.env.NEXT_PUBLIC_ENGINE === 'api' ? 'api' : 'mock';

/** The demo's site. With the real API the sites come from GET /sites: see site.ts. */
export const SITE = {
  name: 'Café Linde',
  host: 'cafe-linde.at',
  previewHost: 'draft--cafe-linde.pass.app',
};

/** The person and team of the demo. With the real API it is whoever signed in: see me() in session.ts. */
export const USER = {
  name: 'Yan Shytyk',
  short: 'Yan',
  who: 'Yan · team',
  initials: 'YS',
  avatar: null,
};

export const TEAM = {
  name: 'Yan’s studio',
  plan: 'Hobby',
};
