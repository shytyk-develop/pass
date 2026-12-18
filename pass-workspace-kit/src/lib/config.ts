/**
 * Which engine drives the screen: `api` talks to the Pass API (backend/), `mock` plays the scripted
 * Café Linde demo. NEXT_PUBLIC_ENGINE decides; without it, `api` when NEXT_PUBLIC_API_URL is set.
 */
export const ENGINE: 'api' | 'mock' =
  process.env.NEXT_PUBLIC_ENGINE === 'api' || process.env.NEXT_PUBLIC_ENGINE === 'mock'
    ? process.env.NEXT_PUBLIC_ENGINE
    : process.env.NEXT_PUBLIC_API_URL ? 'api' : 'mock';

const MOCK = ENGINE === 'mock';

const PROD_URL = MOCK ? null : process.env.NEXT_PUBLIC_PROD_URL || process.env.NEXT_PUBLIC_SITE_URL || null;

function domainOf(url: string | null) {
  try { return url ? new URL(url).host.replace(/^www\./, '') : ''; } catch { return ''; }
}

/** Domain of the production site. The name and host on screen follow it; the env names are only a fallback. */
const DOMAIN = domainOf(PROD_URL);

/** Live site the workspace is editing. Preview URLs come from the engine when a draft exists. */
export const SITE = {
  /** demopass.vercel.app → demopass; a custom domain is shown as is. */
  name: DOMAIN.replace(/\.vercel\.app$/, '') || process.env.NEXT_PUBLIC_SITE_NAME || (MOCK ? 'Café Linde' : 'Site'),
  host: DOMAIN || process.env.NEXT_PUBLIC_SITE_HOST || (MOCK ? 'cafe-linde.at' : 'site.example'),
  /** Production address shown in Live mode (api engine). */
  prodUrl: PROD_URL,
  /** Shown in Draft mode until there is a preview; the frame shows the live site then. */
  previewHost: DOMAIN || process.env.NEXT_PUBLIC_PREVIEW_HOST || (MOCK ? 'draft--cafe-linde.pass.app' : 'draft.pass.app'),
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
