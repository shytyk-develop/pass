// How far the screen is with telling what an audit has done. The backend is asked every few seconds, and a step on GitHub
// brings all that it has found at once. Such a batch is shown one by one, and never later than MOST_MS after it came.
import { create } from 'zustand';
import { auditing } from './audit';
import type { WorkspaceState } from './engine/types';
import { providerOf } from './models';
import { useWorkspace } from './store';
import { actsOf, current, type Act } from './view/acts';
import { checkName } from './view/checks';

const STEP_MS = 100;
const MOST_MS = 1_400;

/** `shown`: so many of the lines are on screen. `key`: of which audit. */
export const usePlay = create<{ key: string; shown: number }>()(() => ({ key: '', shown: 0 }));

/** A source as the screen calls it. */
export const sourceName = (s: Pick<WorkspaceState, 'catalogue'>, id: string) => providerOf(s.catalogue, id)?.name ?? id;
export const actsNow = (s: WorkspaceState): Act[] => actsOf(current(s.geo), (id) => sourceName(s, id), checkName);

let timer: ReturnType<typeof setTimeout> | undefined;
let pause = STEP_MS;

function next() {
  timer = undefined;
  const { shown } = usePlay.getState();
  const all = actsNow(useWorkspace.getState()).length;
  if (shown >= all) return;
  usePlay.setState({ shown: shown + 1 });
  if (shown + 1 < all) timer = setTimeout(next, pause);
}

/** Nobody sees it, or nobody wants to see things move: then all of it is there at once. */
const still = () => document.hidden || matchMedia('(prefers-reduced-motion: reduce)').matches;

function look(s: WorkspaceState, before: WorkspaceState) {
  const geo = current(s.geo);
  const key = geo ? s.siteId + ' ' + (geo.run?.id ?? 'check') : '';
  const all = actsNow(s).length;
  const was = usePlay.getState();
  // A finished audit changes too: its findings are fixed, and the site is checked again. That is not told here.
  const goes = geo?.run ? auditing(geo) || auditing(before.geo) : !!(geo?.running || before.geo?.running);
  // What was there when the page was loaded has happened already, and is not told again.
  if (key !== was.key || all <= was.shown || still() || !(goes || timer)) {
    clearTimeout(timer);
    timer = undefined;
    if (key !== was.key || all !== was.shown) usePlay.setState({ key, shown: all });
    return;
  }
  pause = Math.min(STEP_MS, MOST_MS / (all - was.shown));
  timer ??= setTimeout(next, pause);
}

useWorkspace.subscribe((s, before) => { if (s.geo !== before.geo || s.siteId !== before.siteId || s.catalogue !== before.catalogue) look(s, before); });
