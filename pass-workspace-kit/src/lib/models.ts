// Who can work on a site. The list itself is in backend/app/providers.py and comes with GET /agents: a new model
// needs no change here.
import type { ApiAgent } from './engine/client';

/** How hard a model thinks. */
export type Effort = { id: string; name: string; hint: string };
/** `efforts`: ids, the least first; empty when the model has no such setting. `effort`: the usual one. */
export type Model = { id: string; name: string; hint: string; efforts: string[]; effort: string };
/** A secret of the repository. Pass knows its name only. `note`: what one should know before using it. */
export type Key = { auth: string; secret: string; name: string; billing: string; note: string; get_url: string | null };
/** `agent`: who does the work, as the chat calls it. The first key and `model` are the usual ones. */
export type Provider = { id: string; name: string; agent: string; keys: Key[]; models: Model[]; model: string };
export type Catalogue = { providers: Provider[]; efforts: Effort[] };

/** What a message goes with. `effort` is empty for a model without that setting. */
export type Choice = { provider: string; model: string; effort: string };

/** Who worked before there was a choice. */
export const CLAUDE = 'claude';
export const NO_CHOICE: Choice = { provider: CLAUDE, model: '', effort: '' };

export const providerOf = (list: Catalogue | null, id: string) => list?.providers.find((p) => p.id === id);
/** Who was asked in an audit: a provider, or Google itself. */
export const sourceName = (list: Catalogue | null, id: string) => (id === 'google' ? 'Google' : providerOf(list, id)?.name ?? id);
export const modelOf = (list: Catalogue | null, { provider, model }: Choice) => providerOf(list, provider)?.models.find((m) => m.id === model);
/** The levels of a model, the least first. */
export const effortsOf = (list: Catalogue | null, model: Model | undefined) => list?.efforts.filter((e) => model?.efforts.includes(e.id)) ?? [];

/** “Codex”. The demo has no list. */
export const agentName = (list: Catalogue | null, provider: string) => (list ? providerOf(list, provider)?.agent ?? 'The agent' : 'Claude');
/** “Claude Sonnet”, “Codex GPT-6.2 Sol”, “Gemini 4 Neon”. No model: from before it could be chosen. */
export function fullName(list: Catalogue | null, provider: string, model: string | null): string {
  const agent = agentName(list, provider);
  const name = model && (providerOf(list, provider)?.models.find((m) => m.id === model)?.name ?? model);
  return !name ? agent : name.startsWith(agent) ? name : agent + ' ' + name;
}

/** Pass's file is in the repository, so a key is all that can be missing. */
export const hasFile = (agent: ApiAgent) => agent.state === 'ready' || agent.state === 'needs_token';
export const siteKey = (agent: ApiAgent | null, provider: string) => agent?.providers.find((p) => p.id === provider);
/** What keeps a provider from working on the site, so far as anybody has looked. */
export const missing = (agent: ApiAgent | null, provider: string) => (!agent ? null : !hasFile(agent) ? 'file' : siteKey(agent, provider)?.ready ? null : 'key');
/** A subscription comes with a token. */
export const keyWord = (auth: string | undefined) => (auth === 'subscription' ? 'token' : 'key');

/** The usual model of a provider, or the given one, with its usual effort. `effort` is kept if the model has it. */
export function choiceOf(list: Catalogue | null, provider: string, model?: string, effort?: string): Choice {
  const known = providerOf(list, provider) ?? list?.providers[0];
  const m = known?.models.find((x) => x.id === model) ?? known?.models.find((x) => x.id === known.model);
  return known && m ? { provider: known.id, model: m.id, effort: effort && m.efforts.includes(effort) ? effort : m.effort } : NO_CHOICE;
}

/** What was chosen last for a site, in this browser. Every person has their own id for a site. */
const KEYS = { provider: (siteId: string) => 'pass-provider:' + siteId, model: (siteId: string) => 'pass-model:' + siteId, effort: (siteId: string) => 'pass-effort:' + siteId };
const saved = (key: string) => { try { return localStorage.getItem(key) ?? undefined; } catch { return undefined; } };

/** A model without a provider was saved when there was only Claude. */
export const lastChoice = (siteId: string, list: Catalogue | null) => choiceOf(list, saved(KEYS.provider(siteId)) ?? CLAUDE, saved(KEYS.model(siteId)), saved(KEYS.effort(siteId)));
export const hasChosen = (siteId: string) => !!(saved(KEYS.provider(siteId)) ?? saved(KEYS.model(siteId)));
export function rememberChoice(siteId: string, choice: Choice) {
  try { for (const part of ['provider', 'model', 'effort'] as const) localStorage.setItem(KEYS[part](siteId), choice[part]); } catch { /* not remembered */ }
}
export function forgetChoice(siteId: string) {
  try { for (const key of Object.values(KEYS)) localStorage.removeItem(key(siteId)); } catch { /* nothing to forget */ }
}
