import { SITES } from '../engine/data';
import type { WorkspaceState } from '../engine/types';
import type { Derived } from './derive';

type K = 'grey' | 'blue' | 'working' | 'live';

export function sidebarView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing } = d;
  const siteState = busy ? 'working' : s.awaiting || reviewing ? 'review' : 'live';
  const sites = SITES.map((x) => {
    const state = x.active ? siteState : 'live';
    return { ...x, bg: x.active ? 'var(--surface)' : 'transparent', fg: x.active ? 'var(--text)' : 'var(--muted)', working: state === 'working', idle: state !== 'working', dot: state === 'review' ? 'var(--accent-text)' : 'var(--ok)', status: state === 'review' ? 'Waiting for review' : 'Live' };
  });

  const reqRows = s.history.map((r) => {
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
    return { key: 'r' + r.id, title: r.text, k, meta, cur };
  });
  const nq = s.navQ.trim().toLowerCase();
  const liveTag = s.version ? 'v' + s.version : '';
  const history = reqRows.filter((h) => !nq || h.title.toLowerCase().indexOf(nq) >= 0).map((h) => ({
    key: h.key, title: h.title, meta: h.meta, isWorking: h.k === 'working', isBlue: h.k === 'blue', isLive: h.k === 'live', isGrey: h.k === 'grey',
    checkColor: liveTag && h.meta === liveTag ? 'var(--ok)' : 'var(--subtle)',
    bg: h.cur ? 'var(--surface)' : 'transparent', fg: h.cur ? 'var(--text)' : 'var(--muted)',
    metaColor: h.k === 'working' || h.k === 'blue' ? 'var(--accent-text)' : liveTag && h.meta === liveTag ? 'var(--ok)' : 'var(--subtle)',
  }));

  return {
    sites, history, noHistory: history.length === 0, navQ: s.navQ,
    cantStart: busy || !!s.awaiting, newFg: busy || s.awaiting ? 'var(--subtle)' : 'var(--text)',
  };
}
