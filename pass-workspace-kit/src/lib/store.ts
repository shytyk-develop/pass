import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { ENGINE, SITE } from './config';
import { idleChecks } from './engine/data';
import { mockSeed } from './engine/mock-data';
import { useMockSite } from './engine/mock-site';
import { createApiEngine } from './engine/api';
import { createMockEngine } from './engine/mock';
import type { Engine, LogSrc, Mode, Tab, WorkspaceState } from './engine/types';
import { focus, scrollPreviewTop, scrollToAgent } from './focus';
import { DEFAULT_MODEL } from './models';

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
    prodUrl: null,
    siteName: ENGINE === 'mock' ? SITE.name : '',
    siteHost: ENGINE === 'mock' ? SITE.host : '',
    sites: [], siteId: null, requests: [], openId: null, load: ENGINE === 'mock' ? 'ready' : 'loading', adding: false, removing: null,
    model: DEFAULT_MODEL, phase: null, agent: null, agentError: '', offerAgent: false,
    now,
    mc: 0,
    lid: 0,
    ...(ENGINE === 'mock' ? mockSeed(now) : {}),
  };
}

/** What survives a page reload in the demo. Timers, the typed text and search fields do not. */
const saved = (s: WorkspaceState) => ({
  messages: s.messages, logs: s.logs, cards: s.cards, deployments: s.deployments, history: s.history,
  version: s.version, request: s.request, reqId: s.reqId, next: s.next, mode: s.mode, tab: s.tab,
  awaiting: s.awaiting, ready: s.ready, stopped: s.stopped, previewUrl: s.previewUrl,
  mc: s.mc, lid: s.lid, // last message and log ids: new ones must not repeat them
  mockSite: useMockSite.getState(), // href and the page changes of the mock site
});

const NOT_SAVED = { getItem: () => null, setItem: () => {}, removeItem: () => {} };

// The demo's workspace lives in this browser. With the real API the backend keeps everything.
export const useWorkspace = create<WorkspaceState>()(persist(() => fresh(), {
  name: 'pass-workspace-v1',
  storage: createJSONStorage(() => (ENGINE === 'api' ? NOT_SAVED : {
    getItem: (k) => localStorage.getItem(k),
    // A full or blocked storage must not break the running request.
    setItem: (k, v) => { try { localStorage.setItem(k, v); } catch { /* not saved */ } },
    removeItem: (k) => localStorage.removeItem(k),
  })),
  partialize: saved,
  merge: (stored, current) => {
    if (!stored) return current;
    const { mockSite, ...state } = stored as ReturnType<typeof saved>;
    useMockSite.setState(mockSite);
    return { ...current, ...state };
  },
  skipHydration: true, // ui.restore() loads it once the screen is mounted
}));

const get = useWorkspace.getState;
const set = useWorkspace.setState;

// The screen talks to an engine only, and user actions update the store at once. Agent progress (thinking,
// plans, steps, drafts) arrives through Engine.ingest: from the Pass API, or from the scripted demo.
/** The real engine with its sites and history; null in the demo. */
export const api = ENGINE === 'api' ? createApiEngine({ get, set }) : null;
export const engine: Engine = api ?? createMockEngine({ get, set });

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
  /** Bring the Claude card on screen, where its setup goes on. */
  showAgent: () => { set({ tab: 'preview' }); scrollToAgent(); },
  answerOption: (n: number) => {
    const s = get();
    const m = s.messages.find((x) => x.id === s.awaiting);
    const o = m && m.kind === 'ask' ? m.options[n - 1] : undefined;
    if (!o) return false;
    engine.answer(o);
    return true;
  },
  newRequest: () => { engine.newSession(); focus('composer'); },
  /** From the draft under review to a new request. What is typed already was meant for it. */
  leaveDraft: () => {
    const { draft } = get();
    engine.newSession();
    set({ draft });
    focus('composer');
  },
  focusSearch: () => focus('search'),
  tick: () => { set({ now: Date.now() }); api?.tick(); },
  rollbackPrev: () => { const p = get().deployments[1]; if (p) engine.rollback(p.v); },
  setAdding: (adding: boolean) => set({ adding }),
  setRemoving: (removing: string | null) => set({ removing }),
  /** Load the workspace: from the backend, or in the demo from localStorage, which is read synchronously. */
  restore: () => {
    if (api) { void api.load(); return; }
    void useWorkspace.persist.rehydrate();
    engine.resume();
  },
  /** Stop timers and polling; the saved workspace stays. */
  leave: () => { engine.dispose(); set({ toast: null }); },
};
