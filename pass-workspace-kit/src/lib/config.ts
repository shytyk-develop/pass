/**
 * Which engine drives the screen: `api` talks to the Pass API (backend/), `mock` plays the scripted
 * Café Linde demo. NEXT_PUBLIC_ENGINE decides; without it, `api` when NEXT_PUBLIC_API_URL is set.
 */
export const ENGINE: 'api' | 'mock' =
  process.env.NEXT_PUBLIC_ENGINE === 'api' || process.env.NEXT_PUBLIC_ENGINE === 'mock'
    ? process.env.NEXT_PUBLIC_ENGINE
    : process.env.NEXT_PUBLIC_API_URL ? 'api' : 'mock';

const MOCK = ENGINE === 'mock';

/** Live site the workspace is editing. Preview URLs come from the engine when a draft exists. */
export const SITE = {
  name: process.env.NEXT_PUBLIC_SITE_NAME || (MOCK ? 'Café Linde' : 'Site'),
  host: process.env.NEXT_PUBLIC_SITE_HOST || (MOCK ? 'cafe-linde.at' : 'site.example'),
  /** Production address shown in Live mode (api engine). */
  prodUrl: MOCK ? null : process.env.NEXT_PUBLIC_PROD_URL || process.env.NEXT_PUBLIC_SITE_URL || null,
  previewHost: process.env.NEXT_PUBLIC_PREVIEW_HOST || (MOCK ? 'draft--cafe-linde.pass.app' : 'draft.pass.app'),
};

export const USER = {
  name: 'Yan Shytyk',
  short: 'Yan',
  role: 'Owner',
  who: 'Yan · team',
  initials: 'YS',
};

export const TEAM = {
  name: 'Yan’s studio',
  plan: 'Hobby',
};

/** Pass API (backend/). Set NEXT_PUBLIC_API_URL on Vercel to the deployed API, e.g. https://pass-api.onrender.com. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
