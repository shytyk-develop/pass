import { ENGINE } from '../config';
import type { ApiSummary } from '../engine/client';
import { MOCK_SITES } from '../engine/mock-data';
import type { WorkspaceState } from '../engine/types';
import { siteLabel, versionsOf } from '../site';
import type { Derived } from './derive';

type K = 'grey' | 'blue' | 'working' | 'live';

/** `id` opens the request; the demo's rows have none. */
type Row = { id: string | null; key: string; title: string; k: K; meta: string; cur: boolean };

const API_ROW: Record<Exclude<ApiSummary['status'], 'live'>, [K, string]> = {
  thinking: ['working', 'Working'], queued: ['working', 'Queued'], working: ['working', 'Working'], building: ['working', 'Working'], deploying: ['working', 'Shipping'],
  review: ['blue', 'Draft'], failed: ['grey', 'Failed'], stopped: ['grey', 'Stopped'],
};

/** The backend's history. The request on screen is ahead of it, so its state comes from the screen. */
function apiRows(s: WorkspaceState, d: Derived): Row[] {
  const versions = versionsOf(s.requests);
  return s.requests.map((r) => {
    const cur = r.id === s.openId;
    let [k, meta]: [K, string] = r.stopping ? ['grey', 'Stopped'] : r.status === 'live' ? ['live', 'v' + versions.get(r.id)] : API_ROW[r.status];
    if (cur && s.load === 'ready') {
      if (d.busy) [k, meta] = ['working', s.shipping ? 'Shipping' : s.phase === 'queued' ? 'Queued' : 'Working'];
      else if (d.reviewing) [k, meta] = ['blue', 'Draft'];
      else if (s.stopped && s.phase !== 'failed' && r.status !== 'failed') [k, meta] = ['grey', 'Stopped'];
    }
    return { id: r.id, key: r.id, title: r.text, k, meta, cur };
  });
}

export function sidebarView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing } = d;
  const siteState = busy ? 'working' : s.awaiting || reviewing ? 'review' : 'live';
  const known = ENGINE === 'mock' ? MOCK_SITES : s.sites.map((x) => {
    const { name } = siteLabel(x);
    return { id: x.id, name, initial: name.charAt(0).toUpperCase(), active: x.id === s.siteId };
  });
  const sites = known.map((x) => {
    const state = x.active ? siteState : 'live';
    return { ...x, bg: x.active ? 'var(--surface)' : 'transparent', fg: x.active ? 'var(--text)' : 'var(--muted)', working: state === 'working', idle: state !== 'working', dot: state === 'review' ? 'var(--accent-text)' : 'var(--ok)', status: state === 'review' ? 'Waiting for review' : 'Live' };
  });

  const reqRows: Row[] = ENGINE === 'api' ? apiRows(s, d) : s.history.map((r) => {
    const cs = s.cards.filter((c) => c.reqId === r.id);
    const cur = !!s.request && s.request.id === r.id;
    const liveVer = cs.filter((c) => c.status === 'live').reduce((m, c) => Math.max(m, c.ver || 0), 0);
    let k: K = 'grey', meta = '—';
    if (cur && s.awaiting) { k = 'blue'; meta = 'Question'; }
    else if (cur && busy) { k = 'working'; meta = 'Working'; }
    else if (cs.some((c) => c.status === 'review')) { k = 'blue'; meta = 'Draft'; }
    else if (liveVer) { k = 'live'; meta = 'v' + liveVer; }
    else if (cs.some((c) => c.status === 'reverted')) meta = 'Reverted';
    else if (cs.some((c) => c.status === 'discarded')) meta = 'Discarded';
    else if (cs.some((c) => c.status === 'stopped')) meta = 'Stopped';
    return { id: null, key: 'r' + r.id, title: r.text, k, meta, cur };
  });
  const nq = s.navQ.trim().toLowerCase();
  const liveTag = s.version ? 'v' + s.version : '';
  const history = reqRows.filter((h) => !nq || h.title.toLowerCase().indexOf(nq) >= 0).map((h) => ({
    id: h.id, key: h.key, title: h.title, meta: h.meta, isWorking: h.k === 'working', isBlue: h.k === 'blue', isLive: h.k === 'live', isGrey: h.k === 'grey',
    checkColor: liveTag && h.meta === liveTag ? 'var(--ok)' : 'var(--subtle)',
    bg: h.cur ? 'var(--surface)' : 'transparent', fg: h.cur ? 'var(--text)' : 'var(--muted)',
    metaColor: h.k === 'working' || h.k === 'blue' ? 'var(--accent-text)' : liveTag && h.meta === liveTag ? 'var(--ok)' : 'var(--subtle)',
  }));

  const cantStart = busy || !!s.awaiting || (ENGINE === 'api' && (!s.siteId || s.load !== 'ready'));
  return {
    sites, history, noHistory: history.length === 0, navQ: s.navQ,
    siteName: s.siteName, loading: s.load === 'loading',
    cantStart, newFg: cantStart ? 'var(--subtle)' : 'var(--text)',
  };
}
