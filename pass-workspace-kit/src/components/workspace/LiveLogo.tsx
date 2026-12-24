'use client';
import { useEffect, useRef } from 'react';
import { drawMorph, eyes, pencil, type Morph } from '@/lib/logo-morphs';
import { Logo } from './icons';

const FPS = 60;
const COLUMNS = 16;
/** Room around the logo on each side, in logo sizes: what it turns into is allowed to leave its place. */
const ROOM = 0.4;
/** Once the work is over, what is left of a morph takes no longer than this. */
const LAST_MS = 1200;

/**
 * Draws all the frames of a morph on one canvas and moves it behind a window of one frame. A film like that is played by
 * the compositor: it does not stutter while the page is busy.
 */
function play(film: HTMLCanvasElement, morph: Morph, size: number): Animation {
  const dpr = window.devicePixelRatio || 1;
  // In whole pixels of the screen, or the frames would be blurred.
  const logo = Math.round(size * dpr);
  const cell = logo + 2 * Math.ceil(logo * ROOM);
  const count = Math.round(morph.seconds * FPS);
  film.width = cell * COLUMNS;
  film.height = cell * Math.ceil(count / COLUMNS);
  film.style.width = `${film.width / dpr}px`;
  film.style.height = `${film.height / dpr}px`;
  const box = film.parentElement as HTMLElement;
  box.style.width = box.style.height = `${cell / dpr}px`;
  box.style.left = box.style.top = `${(logo - cell) / 2 / dpr}px`;

  const c = film.getContext('2d');
  const frames: Keyframe[] = [];
  for (let i = 0; i < count; i++) {
    const x = (i % COLUMNS) * cell, y = Math.floor(i / COLUMNS) * cell;
    if (c) {
      c.save();
      c.beginPath();
      c.rect(x, y, cell, cell);
      c.clip();
      drawMorph(c, morph, i / FPS, x + cell / 2, y + cell / 2, logo);
      c.restore();
    }
    frames.push({ transform: `translate(${-x / dpr}px,${-y / dpr}px)`, offset: i / count, easing: 'step-end' });
  }
  frames.push({ ...frames[count - 1], offset: 1 });
  return film.animate(frames, { duration: (count * 1000) / FPS });
}

/** The pencil is something special: between two of them the eyes come at least this many times. */
const EYES_BETWEEN = 2;

/**
 * The logo that turns into a pair of eyes, again and again, for as long as `live`. While `drawing` it is a pencil now and
 * then. When the work is over it hurries back to being the logo and stays still.
 */
export function LiveLogo({ size, live, drawing }: { size: number; live: boolean; drawing: boolean }) {
  const still = useRef<HTMLSpanElement>(null);
  const film = useRef<HTMLCanvasElement>(null);
  const wanted = useRef(live);
  const now = useRef<Animation | null>(null);
  const draws = useRef(false);
  /** Drawing has begun and the pencil has not been seen yet: it still comes, even if the drawing was over quickly. */
  const owed = useRef(false);

  useEffect(() => {
    draws.current = drawing;
    if (drawing) owed.current = true;
  }, [drawing]);

  useEffect(() => {
    wanted.current = live;
    if (!live) {
      const left = Number(now.current?.effect?.getComputedTiming().endTime ?? 0) - Number(now.current?.currentTime ?? 0);
      if (left > LAST_MS) now.current?.updatePlaybackRate(left / LAST_MS);
      return;
    }
    if (now.current || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    void (async () => {
      let looked = EYES_BETWEEN, drew = false;
      while (wanted.current && film.current && still.current) {
        const draw = looked >= EYES_BETWEEN && (draws.current || (owed.current && !drew));
        if (draw) { drew = true; owed.current = false; looked = 0; } else looked++;
        now.current = play(film.current, draw ? pencil : eyes, size);
        still.current.style.visibility = 'hidden';
        try { await now.current.finished; } catch { return; } // cancelled: it is off the page
      }
      now.current = null;
      owed.current = false;
      if (still.current) still.current.style.visibility = '';
      if (film.current) film.current.width = film.current.height = 0;
    })();
  }, [live, size]);

  useEffect(() => () => {
    now.current?.cancel();
    now.current = null;
  }, []);

  return (
    <span className="live-logo" data-live={live} style={{ position: 'relative', display: 'block', width: size, height: size }} aria-hidden="true">
      <span ref={still} style={{ display: 'block' }}><Logo size={size} /></span>
      <span style={{ position: 'absolute', overflow: 'hidden', pointerEvents: 'none' }}>
        <canvas ref={film} width={0} height={0} style={{ display: 'block', maxWidth: 'none' }} />
      </span>
    </span>
  );
}
