/** Live site the workspace is editing. Preview URLs come from the engine when a draft exists. */
export const SITE = {
  name: process.env.NEXT_PUBLIC_SITE_NAME || 'Site',
  host: process.env.NEXT_PUBLIC_SITE_HOST || 'site.example',
  prodUrl: process.env.NEXT_PUBLIC_SITE_URL || null,
  previewHost: process.env.NEXT_PUBLIC_PREVIEW_HOST || 'draft.pass.app',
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
