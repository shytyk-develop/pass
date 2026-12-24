/** ClaudeModel in backend/app/models.py. */
export type ClaudeModel = 'haiku' | 'sonnet' | 'opus';

export const MODELS: { id: ClaudeModel; name: string; hint: string }[] = [
  { id: 'haiku', name: 'Haiku', hint: 'small edits' },
  { id: 'sonnet', name: 'Sonnet', hint: 'most changes' },
  { id: 'opus', name: 'Opus', hint: 'complex work, uses limits faster' },
];
export const DEFAULT_MODEL: ClaudeModel = 'sonnet';

export const modelName = (id: ClaudeModel) => MODELS.find((m) => m.id === id)?.name ?? id;

/** The model picked last for a site, in this browser. Every person has their own id for a site. */
const key = (siteId: string) => 'pass-model:' + siteId;

export function lastModel(siteId: string): ClaudeModel {
  try {
    const saved = localStorage.getItem(key(siteId));
    return MODELS.find((m) => m.id === saved)?.id ?? DEFAULT_MODEL;
  } catch { return DEFAULT_MODEL; }
}

export function rememberModel(siteId: string, model: ClaudeModel) {
  try { localStorage.setItem(key(siteId), model); } catch { /* not remembered */ }
}

export function forgetModel(siteId: string) {
  try { localStorage.removeItem(key(siteId)); } catch { /* nothing to forget */ }
}
