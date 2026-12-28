import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { ENGINE, SITE } from './config';
import { idleChecks } from './engine/data';
import { mockSeed } from './engine/mock-data';
import { useMockSite } from './engine/mock-site';
import { createApiEngine } from './engine/api';
import { createMockEngine } from './engine/mock';
import type { Action, Engine, LogSrc, Mode, Panel, Target, WorkspaceState } from './engine/types';
import { focus, showResult } from './focus';
import { CLAUDE, NO_CHOICE } from './models';
import { targetNamed } from './site';

/** The Logs window as it opens: the open request, nothing filtered out. */
const ALL_LINES = { logAll: false, logSrc: 'all', logQ: '', logWarn: false, logOpen: null } as const;

export function fresh(now = Date.now()): WorkspaceState {
  return {
    draft: '', version: 0, next: 1, reqId: 0, request: null, splitting: false, shipping: false, ship: 'idle', ready: false, awaiting: null, stopped: false,
    mode: 'live', panel: null, open: {}, toast: null,
    ...ALL_LINES, history: [], navQ: '',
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
    catalogue: null, choice: NO_CHOICE, worker: CLAUDE, keyFor: null, phase: null, agent: null, agentError: '', geo: null, geoError: '', geoPicked: null, auditShown: null, fixing: [], offerAgent: false, fit: null, sure: false, restore: null, target: null, turning: false, still: 0, warm: null, reloads: {},
    now,
    mc: 0,
    lid: 0,
    ...(ENGINE === 'mock' ? mockSeed(now) : {}),
  };
}

/** What survives a page reload in the demo. Timers, the typed text and search fields do not. */
const saved = (s: WorkspaceState) => ({
  messages: s.messages, logs: s.logs, cards: s.cards, deployments: s.deployments, history: s.history,
  version: s.version, request: s.request, reqId: s.reqId, next: s.next, mode: s.mode,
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
  openPanel: (panel: Panel) => {
    set({ panel, keyFor: null, ...(panel === 'logs' ? ALL_LINES : {}) });
    if (panel === 'geo') void api?.askGeo(); // a check may be due that the server did not get to
  },
  togglePanel: (panel: Panel) => { if (get().panel === panel) ui.closePanel(); else ui.openPanel(panel); },
  /** Show in the Agent window how a provider gets its key. */
  addKey: (keyFor: string) => set({ panel: 'agent', keyFor }),
  /** The same in the open window. Empty: close it. */
  askKey: (keyFor: string) => set({ keyFor }),
  closePanel: () => set({ panel: null }),
  setMode: (mode: Mode) => set({ mode }),
  setOpen: (key: string, value: boolean) => set((s) => ({ open: { ...s.open, [key]: value } })),
  /** The lines of one source, of every request in the chat. */
  openLogs: (logSrc: LogSrc) => set({ panel: 'logs', ...ALL_LINES, logAll: true, logSrc }),
  filterLogs: (filter: Partial<Pick<WorkspaceState, 'logAll' | 'logSrc' | 'logQ' | 'logWarn'>>) => set({ ...filter, logOpen: null }),
  clearLogFilters: () => set((s) => ({ ...ALL_LINES, logAll: s.logAll })),
  toggleLogOpen: (id: number) => set((s) => ({ logOpen: s.logOpen === id ? null : id })),
  /** Bring the draft that waits for approval on screen, in the chat. */
  showResult,
  answerOption: (n: number) => {
    const s = get();
    const m = s.messages.find((x) => x.id === s.awaiting);
    const o = m && m.kind === 'ask' ? m.options[n - 1] : undefined;
    if (!o) return false;
    engine.answer(o);
    return true;
  },
  newRequest: () => {
    engine.newSession();
    if (!get().request) set({ auditShown: null }); // an empty chat is asked for
    focus('composer');
  },
  /** From the draft under review to a new request. What is typed already was meant for it. */
  leaveDraft: () => {
    const { draft } = get();
    engine.newSession();
    set({ draft });
    focus('composer');
  },
  focusSearch: () => focus('search'),
  tick: () => { set({ now: Date.now() }); api?.tick(); },
  /** What a message in the chat offers. */
  act: (action: Action) => {
    const s = get();
    if (action === 'versions') ui.openPanel('deploys');
    else if (action === 'update') api?.updateDraft();
    else if (action === 'recheck') api?.recheck();
    else if (action === 'restore') set({ target: s.restore && targetNamed(s.requests, s.restore.name) });
    else if (action === 'again') api?.runAgain();
    else if (s.fixing.length && !s.ready) {
      // Its text only names the findings. What can be edited is which of them to fix. A change to the draft is typed.
      set({ geoPicked: s.fixing });
      ui.openPanel('geo');
    } else {
      const said = s.messages.findLast((m) => m.kind === 'person');
      if (said?.kind === 'person') set({ draft: said.text });
      focus('composer');
    }
  },
  /** Open or close the “Go back” window. */
  setTarget: (target: Target | null) => set({ target }),
  setSure: (sure: boolean) => set({ sure }),
  setAdding: (adding: boolean) => set({ adding }),
  /** The findings that are ticked in the GEO window from now on. */
  pickFindings: (geoPicked: string[]) => set({ geoPicked }),
  /** The site itself is kept: its window stays open for a moment after the site is gone. */
  setRemoving: (id: string | null) => set((s) => ({ removing: s.sites.find((x) => x.id === id) ?? null })),
  /** Load the workspace: from the backend, or in the demo from localStorage, which is read synchronously. */
  restore: () => {
    if (api) { void api.load(); return; }
    void useWorkspace.persist.rehydrate();
    engine.resume();
  },
  /** Stop timers and polling; the saved workspace stays. */
  leave: () => { engine.dispose(); set({ toast: null }); },
};

// The windows tell about the open site. With another one they close.
useWorkspace.subscribe((s, before) => {
  if (s.siteId === before.siteId) return;
  if (s.panel) ui.closePanel();
  if (s.target) ui.setTarget(null);
});
