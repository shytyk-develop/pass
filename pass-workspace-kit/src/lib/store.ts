import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { ENGINE, SITE } from './config';
import { idleChecks } from './engine/data';
import { mockSeed } from './engine/mock-data';
import { useMockSite } from './engine/mock-site';
import { createEngine } from './engine';
import type { LogSrc, Mode, Tab, WorkspaceState } from './engine/types';
import { focus, scrollPreviewTop } from './focus';
import { useSession } from './session';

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
    job: null,
    ...(ENGINE === 'mock' ? mockSeed(now) : {}),
  };
}

/** What survives a page reload. Timers, the typed text and search fields do not. */
const saved = (s: WorkspaceState) => ({
  messages: s.messages, logs: s.logs, cards: s.cards, deployments: s.deployments, history: s.history,
  version: s.version, request: s.request, reqId: s.reqId, next: s.next, mode: s.mode, tab: s.tab,
  awaiting: s.awaiting, ready: s.ready, stopped: s.stopped, previewUrl: s.previewUrl,
  mc: s.mc, lid: s.lid, // last message and log ids: new ones must not repeat them
  job: s.job,
  mockSite: useMockSite.getState(), // href and the page changes of the mock site
});

const STORAGE_KEY = 'pass-workspace-v1';

/** Each signed-in person has their own saved workspace; the demo has the shared one. */
function storageKey() {
  const session = useSession.getState();
  if (session.status !== 'in') return STORAGE_KEY;
  const key = STORAGE_KEY + ':' + session.user.id;
  try {
    // A workspace from before sign-in existed goes to the first person who signs in here.
    const old = localStorage.getItem(STORAGE_KEY);
    if (old && !localStorage.getItem(key)) {
      localStorage.setItem(key, old);
      localStorage.removeItem(STORAGE_KEY);
    }
  } catch { /* blocked storage */ }
  return key;
}

// Temporary: the workspace lives in this browser only, until the backend keeps it.
export const useWorkspace = create<WorkspaceState>()(persist(() => fresh(), {
  name: STORAGE_KEY,
  storage: createJSONStorage(() => ({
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
  /** Load the saved workspace and carry on with its last request. localStorage is read synchronously. */
  restore: () => { useWorkspace.persist.setOptions({ name: storageKey() }); void useWorkspace.persist.rehydrate(); engine.resume(); },
  /** Stop timers and polling; the saved workspace stays. */
  leave: () => { engine.dispose(); set({ toast: null }); },
};
