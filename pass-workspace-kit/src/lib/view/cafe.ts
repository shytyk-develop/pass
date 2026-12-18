// The drawn café site in mock mode: what is live, plus in a draft what waits for review (outlined).
import type { MockSite } from '../engine/mock-site';
import type { PatchKey, Tweak } from '../engine/mock-data';
import type { WorkspaceState } from '../engine/types';

export function cafeView(s: WorkspaceState, m: MockSite) {
  const draftOn = s.mode === 'draft';
  const live: Partial<Record<PatchKey, true>> = {};
  const pend: Partial<Record<PatchKey, true>> = {};
  const T: Tweak = {};
  s.cards.forEach((c) => {
    const info = m.cards[c.id];
    if (!info) return;
    const shown = c.status === 'live' || (draftOn && c.status === 'review');
    if (info.patch && c.status === 'live') live[info.patch] = true;
    if (info.patch && c.status === 'review') pend[info.patch] = true;
    if (shown) Object.assign(T, info.tweak);
  });
  const f = draftOn ? { ...live, ...pend } : live;
  const ol = (p: PatchKey) => (draftOn && pend[p] ? '2px dashed #1f1b16' : '2px solid transparent');
  return {
    navBook: !!f.navBook, heroBook: !!f.heroBook, hours: !!f.hours, hoursLink: !!f.hoursLink,
    navBookOl: ol('navBook'), heroBookOl: ol('heroBook'), hoursOl: ol('hours'), hoursLinkOl: ol('hoursLink'), darkOl: ol('dark'),
    headerBg: f.dark ? (T.lighter ? '#4a4037' : T.green ? '#2f5d46' : '#1f1b16') : '#fdfbf7',
    headerFg: f.dark ? '#efe9de' : '#1f1b16',
    headerMuted: f.dark ? (T.green ? '#cfe0d6' : '#cfc6b8') : '#6b6156',
    bookLabel: T.reserve ? 'Reserve a table' : 'Book a table', bookBg: T.deepGreen ? '#1d3b2c' : '#2f5d46',
    navH: T.big ? '40px' : '34px', navPad: T.big ? '18px' : '14px', navFs: T.big ? '15px' : '14px',
    heroH: T.big ? '50px' : '42px', heroPad: T.big ? '24px' : '18px', heroFs: T.big ? '16px' : '14px',
    sunday: T.brunch ? '9:00–18:00 · brunch till 14:00' : '9:00–18:00',
    hasDraftChanges: Object.keys(pend).length > 0,
  };
}

export type CafeVM = ReturnType<typeof cafeView>;
