/** ClaudeModel in backend/app/models.py. */
export type ClaudeModel = 'haiku' | 'sonnet' | 'opus';
/** ClaudeEffort there: how hard Claude thinks. */
export type ClaudeEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max';

type Named<T> = { id: T; name: string; hint: string };

/** In the order in which a click goes through them. */
export const MODELS: Named<ClaudeModel>[] = [
  { id: 'sonnet', name: 'Sonnet', hint: 'most changes' },
  { id: 'opus', name: 'Opus', hint: 'complex work, uses limits faster' },
  { id: 'haiku', name: 'Haiku', hint: 'small edits' },
];
/** The least is first. */
export const EFFORTS: Named<ClaudeEffort>[] = [
  { id: 'low', name: 'Low', hint: 'quick and cheap' },
  { id: 'medium', name: 'Medium', hint: 'most changes' },
  { id: 'high', name: 'High', hint: 'thinks longer' },
  { id: 'xhigh', name: 'xHigh', hint: 'hard tasks, slower' },
  { id: 'max', name: 'Max', hint: 'as hard as it can, uses the most' },
];
export const DEFAULT_MODEL: ClaudeModel = 'sonnet';
export const DEFAULT_EFFORT: ClaudeEffort = 'medium';

export const modelName = (id: ClaudeModel) => MODELS.find((m) => m.id === id)?.name ?? id;

/** What was picked last for a site, in this browser. Every person has their own id for a site. */
const modelKey = (siteId: string) => 'pass-model:' + siteId;
const effortKey = (siteId: string) => 'pass-effort:' + siteId;

function last<T extends string>(key: string, list: Named<T>[], otherwise: T): T {
  try {
    const saved = localStorage.getItem(key);
    return list.find((x) => x.id === saved)?.id ?? otherwise;
  } catch { return otherwise; }
}
const remember = (key: string, id: string) => { try { localStorage.setItem(key, id); } catch { /* not remembered */ } };

/** What the next message on a site goes with. */
export const lastPick = (siteId: string) => ({ model: last(modelKey(siteId), MODELS, DEFAULT_MODEL), effort: last(effortKey(siteId), EFFORTS, DEFAULT_EFFORT) });
export const rememberModel = (siteId: string, model: ClaudeModel) => remember(modelKey(siteId), model);
export const rememberEffort = (siteId: string, effort: ClaudeEffort) => remember(effortKey(siteId), effort);

export function forgetPick(siteId: string) {
  try { for (const key of [modelKey, effortKey]) localStorage.removeItem(key(siteId)); } catch { /* nothing to forget */ }
}
