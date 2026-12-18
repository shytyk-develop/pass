// The screen talks to an Engine only. User actions update the store immediately.
// Agent progress (think lines, questions, plans, steps, draft) arrives through Engine.ingest:
// from the Pass API in `api` mode, from the scripted Café Linde demo in `mock` mode.
import { ENGINE } from '../config';
import { createApiEngine } from './api';
import { createMockEngine } from './mock';
import type { StoreApi } from './live';
import type { Engine } from './types';

export type { Engine, EngineEvent } from './types';
export type { StoreApi };

export function createEngine(api: StoreApi): Engine {
  return ENGINE === 'mock' ? createMockEngine(api) : createApiEngine(api);
}
