// The screen talks to an Engine only. User actions update the store immediately.
// Agent progress (think lines, questions, plans, steps, draft) arrives through Engine.ingest.
import { createBackendEngine } from './backend';
import type { StoreApi } from './live';
import type { Engine } from './types';

export type { Engine, EngineEvent } from './types';
export type { StoreApi };

export function createEngine(api: StoreApi): Engine {
  return createBackendEngine(api);
}
