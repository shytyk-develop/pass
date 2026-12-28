// What is open in the GEO window. The chat opens things there too, and what somebody has opened stays so while the
// window is closed.
import { create } from 'zustand';
import { useWorkspace } from './store';
import type { RowId } from './view/acts';

/** What another site is to this one. */
export type Kind = 'rival' | 'place';
type Screen = {
  /** The open row. undefined: nobody has chosen, so it is the one that is worked on. */ row: RowId | null | undefined;
  /** What is open in it: a finding, a question or a competitor. */ item: string | null;
  /** The sections that somebody has opened or shut. The others are as they come. */ parts: Record<string, boolean>;
  /** In each list of other sites: only the competitors, or only the places to be listed. */ kinds: Record<string, Kind | null>;
  /** Which of the buttons under the questions is open. */ piece: string | null;
  /** What the pointer or the keyboard is on: its way is lit in the drawing. */ hot: string | null;
  /** The whole log is open in the chat. */ log: boolean;
  /** Is to be brought to the top of the window. */ goal: string | null;
};
const START: Screen = { row: undefined, item: null, parts: {}, kinds: {}, piece: null, hot: null, log: false, goal: null };
export const useScreen = create<Screen>()(() => START);

const set = useScreen.setState;
/** How far the window is scrolled, for when it is opened again. */
export const place = { top: 0 };
export const screen = {
  toggleRow: (row: RowId, open: boolean) => set({ row: open ? null : row, item: null, piece: null, hot: null }),
  toggleItem: (row: RowId, item: string, open: boolean) => set({ row, item: open ? null : item }),
  filter: (list: string, kind: Kind | null) => set((s) => ({ kinds: { ...s.kinds, [list]: kind } })),
  pick: (row: RowId, item: string) => set({ row, item }),
  togglePart: (part: string, open: boolean) => set((s) => ({ parts: { ...s.parts, [part]: !open } })),
  /** From elsewhere: this one, wherever the window is. `part`: a section of the row. What is pressed in the window itself stays where it is. */
  show: (row: RowId, item: string | null, part?: string) => set((s) => ({ row, item, hot: null, goal: part ?? item ?? row, ...(part ? { parts: { ...s.parts, [part]: true }, kinds: {} } : {}) })),
  choose: (piece: string | null) => set({ piece }),
  /** To where the owner confirms the names of the site. */ names: () => set({ row: 'questions', item: null, hot: null, piece: 'edit', goal: 'names' }),
  /** What is open stays so. */ bring: (goal: string) => set({ goal }),
  arrived: () => set({ goal: null }),
  heat: (hot: string | null) => { if (useScreen.getState().hot !== hot) set({ hot }); },
  toggleLog: () => set((s) => ({ log: !s.log })),
};

// Another site or another audit starts anew.
useWorkspace.subscribe((s, before) => {
  if (s.siteId !== before.siteId || (s.geo?.run?.id !== before.geo?.run?.id && before.geo)) { set(START); place.top = 0; }
});
