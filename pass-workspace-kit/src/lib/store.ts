import { create } from 'zustand';
import { ENGINE, SITE } from './config';
import { idleChecks } from './engine/data';
import { mockSeed } from './engine/mock-data';
import { useMockSite } from './engine/mock-site';
import { createEngine } from './engine';
import type { LogSrc, Mode, Tab, WorkspaceState } from './engine/types';
import { focus, scrollPreviewTop } from './focus';

export function fresh(now = Date.now()): WorkspaceState {
  return {
    draft: '', version: 0, next: 1, reqId: 0, request: null, splitting: false, shipping: false, ready: false, awaiting: null, stopped: false,
    mode: 'live', tab: 'preview', open: {}, toast: null, asking: false,
    logSrc: 'all', logQ: '', logWarn: false, logOpen: null, history: [], navQ: '',
    deployments: [],
    cards: [],
    messages: [],
    logs: [],
    checks: idleChecks(),
    previewUrl: null,
    prodUrl: SITE.prodUrl,
    siteHost: SITE.host,
    now,
    mc: 0,
    lid: 0,
    ...(ENGINE === 'mock' ? mockSeed(now) : {}),
  };
}

export const useWorkspace = create<WorkspaceState>()(() => fresh());

const get = useWorkspace.getState;
const set = useWorkspace.setState;

export const engine = createEngine({ get, set });

export const ui = {
  setDraft: (draft: string) => set({ draft }),
  setNavQ: (navQ: string) => set({ navQ }),
  setLogQ: (logQ: string) => set({ logQ, logOpen: null }),
  setTab: (tab: Tab) => set({ tab }),
  setMode: (mode: Mode) => set({ mode }),
  setOpen: (key: string, value: boolean) => set((s) => ({ open: { ...s.open, [key]: value } })),
  openLogs: (logSrc: LogSrc) => set({ tab: 'logs', logSrc, logWarn: false, logQ: '', logOpen: null }),
  pickLogSrc: (logSrc: LogSrc) => set({ logSrc, logOpen: null }),
  clearLogSrc: () => set({ logSrc: 'agents' }),
  clearLogFilters: () => set({ logSrc: 'all', logQ: '', logWarn: false }),
  toggleWarn: () => set((s) => ({ logWarn: !s.logWarn, logOpen: null })),
  toggleLogOpen: (id: number) => set((s) => ({ logOpen: s.logOpen === id ? null : id })),
  toggleLogs: () => set((s) => ({ tab: s.tab === 'logs' ? 'preview' : 'logs' })),
  askChanges: () => { set({ asking: true }); focus('composer'); },
  showLiveSite: () => {
    set({ tab: 'preview', mode: 'live' });
    scrollPreviewTop();
  },
  answerOption: (n: number) => {
    const s = get();
    const m = s.messages.find((x) => x.id === s.awaiting);
    const o = m && m.kind === 'ask' ? m.options[n - 1] : undefined;
    if (!o) return false;
    engine.answer(o);
    return true;
  },
  newRequest: () => { engine.newSession(); focus('composer'); },
  focusSearch: () => focus('search'),
  tick: () => set({ now: Date.now() }),
  rollbackPrev: () => { const p = get().deployments[1]; if (p) engine.rollback(p.v); },
  reset: () => { engine.dispose(); useMockSite.setState({ href: '#book', cards: {} }); set(fresh()); },
};
