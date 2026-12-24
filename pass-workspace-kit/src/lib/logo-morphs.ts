// What the logo turns into while Pass works: its two parts flow into something else, do its work and come back.
// Everything is a function of time, so that a morph can be drawn ahead, see LiveLogo. Each one begins and ends with the
// logo itself: any of them can follow any other.
import { LOGO_BACK, LOGO_FRONT, LOGO_VIEW_BOX } from './logo-shape';

type Pt = readonly [number, number];
/** The outlines of the two parts around the middle of the logo. */
type Pose = { back: Pt[]; front: Pt[] };
export type Morph = { name: string; seconds: number; /** When it starts to turn back. */ away: number; pose: (t: number) => Pose };

const [BOX_X, BOX_Y, BOX] = LOGO_VIEW_BOX.split(' ').map(Number);
const MID = BOX / 2;
/** Points on each outline. */
const N = 144;

// --- Outlines -----------------------------------------------------------------------------

const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const mixAll = (a: Pt[], b: Pt[], k: number): Pt[] => a.map(([x, y], i) => [mix(x, b[i][0], k), mix(y, b[i][1], k)]);

/** Evenly spread points on a closed line. */
function spread(line: Pt[]): Pt[] {
  const closed = [...line, line[0]];
  const far = [0];
  for (let i = 1; i < closed.length; i++) far.push(far[i - 1] + Math.hypot(closed[i][0] - closed[i - 1][0], closed[i][1] - closed[i - 1][1]));
  const out: Pt[] = [];
  let j = 1;
  for (let i = 0; i < N; i++) {
    const want = (far[far.length - 1] * i) / N;
    while (far[j] < want) j++;
    const k = (want - far[j - 1]) / (far[j] - far[j - 1] || 1);
    out.push([mix(closed[j - 1][0], closed[j][0], k), mix(closed[j - 1][1], closed[j][1], k)]);
  }
  return out;
}

const curve = (a: Pt, c: Pt, b: Pt): Pt[] => Array.from({ length: 12 }, (_, i) => {
  const k = (i + 1) / 12;
  return [mix(mix(a[0], c[0], k), mix(c[0], b[0], k), k), mix(mix(a[1], c[1], k), mix(c[1], b[1], k), k)] as const;
});

/** A path of the logo (M, L, Q and Z only). */
function trace(path: string): Pt[] {
  const out: Pt[] = [];
  for (const [, op, rest] of path.matchAll(/([MLQZ])([^MLQZ]*)/g)) {
    const n = (rest.match(/-?[\d.]+/g) ?? []).map(Number);
    const p = (i: number): Pt => [n[i] - BOX_X - MID, n[i + 1] - BOX_Y - MID];
    if (op === 'Q') out.push(...curve(out[out.length - 1], p(0), p(2)));
    else if (op !== 'Z') out.push(p(0));
  }
  return spread(out);
}

/** A polygon with round corners. */
function shape(corners: Pt[], radius: number): Pt[] {
  const out: Pt[] = [];
  corners.forEach((c, i) => {
    const toward = (o: Pt): Pt => {
      const d = Math.hypot(o[0] - c[0], o[1] - c[1]);
      const k = Math.min(radius, d / 2) / d;
      return [mix(c[0], o[0], k), mix(c[1], o[1], k)];
    };
    const a = toward(corners[(i + corners.length - 1) % corners.length]);
    out.push(a, ...curve(a, c, toward(corners[(i + 1) % corners.length])));
  });
  return spread(out);
}

/** The same outline, with its points in the order that brings each one closest to its counterpart on `to`. */
function fit(points: Pt[], to: Pt[]): Pt[] {
  const area = (p: Pt[]) => p.reduce((s, [x, y], i) => { const [u, v] = p[(i + 1) % p.length]; return s + x * v - u * y; }, 0);
  const middle = (p: Pt[]) => [p.reduce((s, q) => s + q[0], 0) / N, p.reduce((s, q) => s + q[1], 0) / N];
  const list = area(points) * area(to) < 0 ? [...points].reverse() : points;
  const [ax, ay] = middle(list), [bx, by] = middle(to);
  let best = 0, least = Infinity;
  for (let shift = 0; shift < N; shift++) {
    let sum = 0;
    for (let i = 0; i < N; i += 3) {
      const p = list[(i + shift) % N];
      sum += (p[0] - ax - to[i][0] + bx) ** 2 + (p[1] - ay - to[i][1] + by) ** 2;
    }
    if (sum < least) { least = sum; best = shift; }
  }
  return list.map((_, i) => list[(i + best) % N]);
}

type Move = { x?: number; y?: number; turn?: number; sx?: number; sy?: number; /** The point it turns and scales around. */ at?: Pt };
function moved(p: Pt[], { x = 0, y = 0, turn = 0, sx = 1, sy = sx, at = [0, 0] }: Move): Pt[] {
  const c = Math.cos((turn * Math.PI) / 180), s = Math.sin((turn * Math.PI) / 180);
  return p.map(([px, py]) => {
    const u = (px - at[0]) * sx, v = (py - at[1]) * sy;
    return [u * c - v * s + at[0] + x, u * s + v * c + at[1] + y];
  });
}

const BACK = trace(LOGO_BACK);
const FRONT = trace(LOGO_FRONT);
const asFront = (corners: Pt[], radius: number) => fit(shape(corners, radius), FRONT);
const box = (w: number, h: number, x = 0, y = 0): Pt[] => [[x - w / 2, y - h / 2], [x + w / 2, y - h / 2], [x + w / 2, y + h / 2], [x - w / 2, y + h / 2]];

// --- Time ---------------------------------------------------------------------------------

type Ease = (k: number) => number;
const soft: Ease = (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2);
const out: Ease = (k) => 1 - (1 - k) ** 4;
/** Goes a little too far and comes back. */
const spring: Ease = (k) => 1 + 2.3 * (k - 1) ** 3 + 1.3 * (k - 1) ** 2;

/** A value over time: [second, value, how it gets there]. */
function track(t: number, ...keys: [number, number, Ease?][]): number {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    const [at, value, ease = soft] = keys[i];
    if (t < at) return mix(keys[i - 1][1], value, ease((t - keys[i - 1][0]) / (at - keys[i - 1][0])));
  }
  return keys[keys.length - 1][1];
}

/** 0: the logo, 1: what it turns into. The front part follows a moment later, both on the way there and back. */
const turned = (t: number, away: number, late = 0) => track(t, [0.12 + late, 0], [0.68 + late, 1, spring], [away + late, 1], [away + 0.5 + late, 0, soft]);
const LATE = 0.07;

// --- The two ------------------------------------------------------------------------------

/** Two eyes that look around and blink. */
export const eyes: Morph = (() => {
  const oval = spread(Array.from({ length: 96 }, (_, i): Pt => [94 * Math.cos((i * Math.PI) / 48), 134 * Math.sin((i * Math.PI) / 48)]));
  const left = fit(oval, BACK), right = fit(oval, FRONT);
  const away = 2.95;
  return {
    name: 'eyes', seconds: 3.75, away,
    pose: (t) => {
      const look = track(t, [0.85, 0], [1.05, -1, out], [1.5, -1], [1.72, 1, out], [2.2, 1], [2.4, 0, out]);
      const up = track(t, [0.85, 0], [1.05, -1, out], [1.5, -1], [1.72, 0.3, out], [2.2, 0.3], [2.4, 0, out]);
      const lid = track(t, [1.52, 1], [1.6, 0.1], [1.72, 1], [2.46, 1], [2.54, 0.1], [2.64, 1], [2.7, 1], [2.78, 0.1], [2.9, 1]);
      // The eye on the far side looks smaller: that is what turns the head.
      const eye = (p: Pt[], side: number) => moved(p, { x: side * 122 + look * 76, y: up * 36, sx: 1 + side * look * 0.1, sy: lid * (1 + side * look * 0.13) });
      return { back: mixAll(BACK, eye(left, -1), turned(t, away)), front: mixAll(FRONT, eye(right, 1), turned(t, away, LATE)) };
    },
  };
})();

/** A pencil that draws a line behind itself. */
export const pencil: Morph = (() => {
  // Standing on its point, which is at 0, 0.
  const body = fit(moved(shape([[0, 0], [78, -122], [78, -404], [-78, -404], [-78, -122]], 24), { turn: 34 }), BACK);
  const away = 2.95;
  return {
    name: 'pencil', seconds: 3.75, away,
    pose: (t) => {
      const go = track(t, [0.8, 0], [1.35, 0.42], [1.5, 0.42], [2.2, 1]);
      const x = mix(-206, 34, go);
      const busy = track(t, [0.8, 0], [0.95, 1], [2.1, 1], [2.3, 0]);
      const wave = Math.sin(t * 21) * busy;
      const lift = track(t, [2.2, 0], [2.5, -40, out], [2.9, -40]);
      const line = asFront(box(Math.max(66, x + 262), 62, -250 + Math.max(66, x + 262) / 2, 226), 31);
      return {
        back: mixAll(BACK, moved(body, { x: x + 10, y: 172 + wave * 11 + lift, turn: wave * 5 + lift * 0.16 }), turned(t, away)),
        front: mixAll(FRONT, line, turned(t, away, LATE)),
      };
    },
  };
})();

// --- Drawing ------------------------------------------------------------------------------

/** Draws the moment `t` with the logo's middle at `x`, `y` and the logo `size` wide. Every morph starts and ends at rest. */
export function drawMorph(c: CanvasRenderingContext2D, morph: Morph, t: number, x: number, y: number, size: number) {
  const pose = t <= 0.12 || t >= morph.seconds - 0.1 ? null : morph.pose(t);
  c.save();
  c.translate(x, y);
  c.scale(size / BOX, size / BOX);
  // The same light on the metal as in LogoGradients.
  // What it turns into is lit evenly: the parts have left the place where the shade belongs.
  const lit = turned(t, morph.away);
  const metal = (from: Pt, to: Pt, start: number, dark: number) => {
    const g = c.createLinearGradient(from[0] - BOX_X - MID, from[1] - BOX_Y - MID, to[0] - BOX_X - MID, to[1] - BOX_Y - MID);
    g.addColorStop(start, '#f8f8f8');
    const tone = Math.round(mix(dark, 236, Math.min(1, lit)));
    g.addColorStop(1, `rgb(${tone},${tone},${tone})`);
    return g;
  };
  const part = (points: Pt[] | null, logo: string, fill: CanvasGradient) => {
    c.fillStyle = fill;
    if (points) {
      c.beginPath();
      points.forEach(([px, py], i) => (i ? c.lineTo(px, py) : c.moveTo(px, py)));
      c.closePath();
      c.fill();
    } else {
      const whole = new Path2D();
      whole.addPath(new Path2D(logo), new DOMMatrix([1, 0, 0, 1, -BOX_X - MID, -BOX_Y - MID]));
      c.fill(whole);
    }
  };
  part(pose && pose.back, LOGO_BACK, metal([440, 430], [690, 680], 0.45, 180));
  part(pose && pose.front, LOGO_FRONT, metal([620, 620], [800, 800], 0.3, 184));
  c.restore();
}
