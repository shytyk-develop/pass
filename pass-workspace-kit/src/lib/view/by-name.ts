import type { ApiGeoResearch, ApiGoogle } from '../engine/client';

/** What Google shows for the name of the site. The agent has searched for it by itself and does not know better. Null: Google was not asked, or for other customers. An older server leaves the comparison to the window. */
export const byName = (google: ApiGoogle | null, r: Pick<ApiGeoResearch, 'country' | 'language'>) =>
  (google && google.country === r.country && google.language === r.language && google.searches.find((s) => s.by_name && s.state !== 'failed')) || null;
