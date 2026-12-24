// What grows out of the thumb at the last level: a trail of pixels to the left with light running along it,
// and one burst when the thumb lands. Drawn on a canvas that is larger than the track by SIDE.
export const TRACK = { width: 138, height: 18, thumb: 12 };
export const SIDE = { x: 20, y: 24 };

type Spark = { x: number; y: number; vx: number; vy: number; age: number; life: number; size: number; hot: number };
export type Trail = { /** 0: hidden, 1: whole. */ grown: number; /** When the thumb landed, in ms; -1: it did not. */ burst: number; sparks: Spark[] };

type Rgb = [number, number, number];
const GREY: Rgb = [107, 107, 107], RED: Rgb = [255, 90, 79], LIGHT: Rgb = [255, 214, 200];
const PITCH = 3.5, DOT = 1.5, LONG = 0.8;

const clamp = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (from: number, to: number, x: number) => { const k = clamp((x - from) / (to - from)); return k * k * (3 - 2 * k); };
const mix = (a: Rgb, b: Rgb, k: number): Rgb => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
const rgb = (c: Rgb, alpha = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${alpha})`;
/** Looks random and is always the same for the same dot. */
const chance = (seed: number) => { const s = Math.sin(seed * 127.1) * 43758.5453; return s - Math.floor(s); };

const COLUMNS = Math.floor((TRACK.width - 4) / PITCH), ROWS = Math.floor((TRACK.height - 3) / PITCH);
const DOTS = Array.from({ length: COLUMNS * ROWS }, (_, i) => {
  const column = Math.floor(i / ROWS), row = i % ROWS;
  return {
    x: (TRACK.width - (COLUMNS - 1) * PITCH) / 2 + column * PITCH, y: (TRACK.height - (ROWS - 1) * PITCH) / 2 + row * PITCH,
    rare: chance(i + 1), late: chance(i + 1.13), phase: chance(i + 1.37) * 6.28, speed: 2 + chance(i + 1.71) * 5,
  };
});

export function arrive(t: Trail, now: number) {
  t.burst = now;
  t.sparks = Array.from({ length: 48 }, (_, i) => {
    const back = i < 34; // most fly along the trail
    const angle = back ? Math.PI + (Math.random() - 0.5) * 1.3 : Math.random() * 6.28;
    const speed = back ? 90 + Math.random() * 300 : 40 + Math.random() * 110;
    return {
      x: TRACK.width - TRACK.thumb / 2, y: TRACK.height / 2 + (Math.random() - 0.5) * 10, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed * 0.7,
      age: 0, life: 0.35 + Math.random() * 0.5, size: Math.random() < 0.25 ? 2 : 1.5, hot: Math.random() * 0.6,
    };
  });
}

/** `thumb`: its left edge. `passed`: seconds since the last frame. */
export function drawTrail(c: CanvasRenderingContext2D, t: Trail, { thumb, now, passed, growing, still }: { thumb: number; now: number; passed: number; growing: boolean; still: boolean }) {
  c.clearRect(-SIDE.x, -SIDE.y, TRACK.width + SIDE.x * 2, TRACK.height + SIDE.y * 2);
  const grown = growing ? 1 - (1 - t.grown) ** 3 : t.grown;
  const long = TRACK.width * LONG, s = now / 1000;
  const since = t.burst < 0 ? Infinity : now - t.burst;
  const flash = Math.exp(-since / 280);

  if (grown > 0) {
    const bloom = c.createLinearGradient(thumb, 0, thumb - long, 0);
    bloom.addColorStop(0, rgb(RED, 0.24 * smooth(0, 0.35, grown)));
    bloom.addColorStop(1, rgb(RED, 0));
    c.fillStyle = bloom;
    c.beginPath();
    c.roundRect(0, 0, thumb + TRACK.thumb / 2, TRACK.height, 5);
    c.fill();
    const lights = still ? [] : [(s * 0.48) % 1.3, (s * 0.48 + 0.62) % 1.3];
    for (const d of DOTS) {
      const n = (thumb - 1 - d.x) / long; // 0 at the thumb, 1 at the end
      if (n < 0 || n > 1) continue;
      const shown = clamp((grown - n * 0.82 - d.late * 0.18) / 0.07);
      if (!shown && grown < 1) continue;
      const light = Math.min(1, lights.reduce((sum, p) => sum + Math.exp(-((n - p) ** 2) / 0.00405), 0)) * smooth(0.55, 1, grown) * (1 - n * 0.35);
      if (d.rare > 0.9 - 0.8 * n ** 0.85 + light * 0.25 + flash * 0.75) continue;
      const twinkle = still ? 1 : 0.66 + 0.34 * Math.sin(s * d.speed + d.phase);
      const alpha = clamp(((0.95 - 0.68 * n) * twinkle + light * 0.6 + flash * 0.7) * (1 - smooth(0.82, 1, n) * 0.6));
      c.fillStyle = rgb(mix(mix(GREY, RED, 1 - smooth(0.2, 1, n) * 0.85), LIGHT, clamp((light + flash) * 0.55)), alpha);
      c.fillRect(d.x - DOT / 2, d.y - DOT / 2, DOT, DOT);
    }
  }

  if (since < 520) { // a ring goes out from the thumb
    const k = since / 520, grow = (1 - (1 - k) ** 3) * 12;
    c.strokeStyle = rgb(RED, 0.8 * (1 - k));
    c.lineWidth = 1.5;
    c.beginPath();
    c.roundRect(thumb - grow, -grow, TRACK.thumb + grow * 2, TRACK.height + grow * 2, 4 + grow);
    c.stroke();
  }
  const slower = Math.exp(-passed * 3.4);
  t.sparks = t.sparks.filter((p) => {
    p.age += passed;
    p.vx *= slower; p.vy *= slower;
    p.x += p.vx * passed; p.y += p.vy * passed;
    const left = 1 - p.age / p.life;
    if (left <= 0) return false;
    c.fillStyle = rgb(mix(RED, LIGHT, Math.min(1, p.hot + Math.max(0, 1 - p.age / 0.12))), left ** 1.3);
    c.fillRect(Math.round(p.x * 2) / 2, Math.round(p.y * 2) / 2, p.size, p.size);
    return true;
  });
}
