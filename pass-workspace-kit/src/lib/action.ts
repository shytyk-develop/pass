import { useCallback, useEffect, useRef, useState } from 'react';

/** Where the work behind a button stands. */
export type ActionStatus = 'idle' | 'busy' | 'done' | 'failed';

/** How long a result stays on the button. */
export const HOLD_MS = { done: 900, failed: 1700 };
/** In a window that closes with it: the color comes, and the window goes. */
const HOLD_CLOSING_MS = 420;
/** A quick answer still shows as work: a spinner that only flashes looks like a glitch. Most of a turn of the arc. */
const MIN_BUSY_MS = 650;
const MIN_BUSY_CLOSING_MS = 250;

export const reason = (err: unknown) => (err instanceof Error ? err.message : String(err));
/** Work that failed, when the reason is shown elsewhere. */
export const FAILED = new Error('');

const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Runs the work behind a button and tells how it goes. `settled` is called once the result has been on the button
 * for a moment: that is the time to close the window or to show the next step, which usually removes the button.
 * `closes`: success closes the window, so all of it is quick, and the button keeps its result while the window leaves.
 * The work may return a function that shows what it changed: it is called when the button turns green, so both are seen at once.
 */
export function useAction({ closes = false } = {}) {
  const [status, setStatus] = useState<ActionStatus>('idle');
  const [error, setError] = useState('');
  const mounted = useRef(false);
  const running = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; clearTimeout(timer.current); };
  }, []);

  const start = useCallback(async (work: () => Promise<unknown> | undefined, settled?: (ok: boolean) => void) => {
    if (running.current) return;
    running.current = true;
    clearTimeout(timer.current);
    setError('');
    setStatus('busy');
    const least = pause(closes ? MIN_BUSY_CLOSING_MS : MIN_BUSY_MS);
    let ok = true;
    let why = '';
    let show: unknown;
    try { show = await work(); } catch (err) { ok = false; why = reason(err); }
    await least;
    if (typeof show === 'function') show(); // also when the window was closed meanwhile
    if (!mounted.current) return;
    setError(why);
    setStatus(ok ? 'done' : 'failed');
    if (!ok) running.current = false; // a press on the red button tries again at once
    timer.current = setTimeout(() => {
      if (!ok || !closes) {
        running.current = false;
        setStatus('idle');
      }
      settled?.(ok);
    }, !ok ? HOLD_MS.failed : closes ? HOLD_CLOSING_MS : HOLD_MS.done);
  }, [closes]);

  return { status, error, start, working: status === 'busy' || status === 'done' };
}
