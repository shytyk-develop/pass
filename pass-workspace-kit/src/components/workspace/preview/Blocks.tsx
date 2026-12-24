// Drawings for the windows, made of the same thing as the logo: solid blocks seen from its angle, with soft corners and
// thin gaps instead of outlines. Each one shows how things are, none is there for decoration.
import type { ReactNode } from 'react';
import type { FileKind } from '@/lib/view/edits';

type Pt = readonly [number, number];

/** The edges of the logo fall by 28°. */
const ACROSS = Math.cos((28 * Math.PI) / 180);
const DOWN = Math.sin((28 * Math.PI) / 180);
/** From the floor to the picture: x goes to the right, y to the left, z up. */
const at = (x: number, y: number, z: number): Pt => [(x - y) * ACROSS, (x + y) * DOWN - z];
const n = (v: number) => Math.round(v * 100) / 100;

/** A closed shape with corners as soft as the logo's. */
function soft(points: Pt[], r: number): string {
  const part = points.map((p, i) => {
    const near = (q: Pt): Pt => {
      const far = Math.hypot(q[0] - p[0], q[1] - p[1]);
      const k = Math.min(r / far, 0.5);
      return [n(p[0] + (q[0] - p[0]) * k), n(p[1] + (q[1] - p[1]) * k)];
    };
    const a = near(points[(i + points.length - 1) % points.length]), b = near(points[(i + 1) % points.length]);
    return `${i ? 'L' : 'M'}${a}Q${n(p[0])} ${n(p[1])} ${b}`;
  });
  return part.join('') + 'Z';
}

/** Lit from the upper left, like the logo. */
const TONE = {
  lit: ['url(#block-lit)', '#b4b4b4', '#858585'],
  mid: ['#8d8d8d', '#666', '#4b4b4b'],
  dark: ['#3b3b3b', '#2c2c2c', '#222'],
} as const;
export type Tone = keyof typeof TONE;

type Box = { x?: number; y?: number; z?: number; w: number; d: number; h: number; tone?: Tone; /** A color of its own instead of a tone. */ paint?: string; gap?: number; r?: number };

const top = ({ x = 0, y = 0, z = 0, w, d, h, r = 3 }: Box) => soft([at(x, y, z + h), at(x + w, y, z + h), at(x + w, y + d, z + h), at(x, y + d, z + h)], r);

export function Block(box: Box) {
  const { x = 0, y = 0, z = 0, w, d, h, tone = 'dark', paint, gap = 0.9, r = 3 } = box;
  const fill = paint ? [paint, `color-mix(in oklab, ${paint} 76%, black)`, `color-mix(in oklab, ${paint} 56%, black)`] : TONE[tone];
  const low = Math.min(r, h / 2), up = z + h - gap, g = gap / 2;
  return (
    <g {...(paint && { stroke: 'rgba(255,255,255,0.22)', strokeWidth: 0.7 })}>
      <path d={top(box)} style={{ fill: fill[0] }} />
      <path d={soft([at(x, y + d, up), at(x + w - g, y + d, up), at(x + w - g, y + d, z), at(x, y + d, z)], low)} style={{ fill: fill[1] }} />
      <path d={soft([at(x + w, y + d - g, up), at(x + w, y, up), at(x + w, y, z), at(x + w, y + d - g, z)], low)} style={{ fill: fill[2] }} />
    </g>
  );
}

/** The light on the brightest side. Once on the page, for all drawings. */
export const BlockLight = () => (
  <svg width="0" height="0" className="absolute" aria-hidden="true">
    <defs><linearGradient id="block-lit" x1="0.2" y1="0" x2="0.85" y2="1"><stop offset="0.35" stopColor="#f8f8f8" /><stop offset="1" stopColor="#c9c9c9" /></linearGradient></defs>
  </svg>
);

const Scene = ({ box, width, className, children }: { box: string; width: number; className?: string; children: ReactNode }) => {
  const [, , w, h] = box.split(' ').map(Number);
  return <svg viewBox={box} width={width} height={n((width * h) / w)} className={'block overflow-visible ' + (className ?? '')} aria-hidden="true">{children}</svg>;
};

// --- Files --------------------------------------------------------------------------------

const Sheet = () => <Block w={46} d={46} h={5} />;

const PageParts = () => (
  <>
    <Block x={4} y={4} z={6} w={38} d={5} h={2} r={1.5} gap={0.5} tone="mid" />
    <Block x={4} y={13} z={6} w={38} d={14} h={5} r={2} tone="lit" />
    <Block x={4} y={31} z={6} w={17} d={11} h={3} r={2} gap={0.6} tone="mid" />
    <Block x={25} y={31} z={6} w={17} d={11} h={3} r={2} gap={0.6} tone="mid" />
  </>
);

/** What kind of file it is. Styles are painted in the colors that the change brings. */
export function FileDrawing({ kind, paints = [] }: { kind: FileKind; paints?: string[] }) {
  return (
    <Scene box="-42 -16 84 64" width={72}>
      {kind === 'styles' ? (
        [...(['dark', 'mid', 'lit'] as const).slice(0, 3 - Math.min(paints.length, 3)), ...paints.slice(0, 3).reverse()].map((fill, i) => (
          <Block key={i} x={4} y={4} z={i * 11 - 4} w={38} d={38} h={6} {...(fill in TONE ? { tone: fill as Tone } : { paint: fill })} />
        ))
      ) : kind === 'part' ? (
        <>
          <Block w={22} d={22} h={13} /><Block x={24} w={22} d={22} h={13} /><Block y={24} w={22} d={22} h={13} />
          <Block x={24} y={24} z={7} w={22} d={22} h={13} tone="lit" />
        </>
      ) : (
        <>
          <Sheet />
          {kind === 'page' && <PageParts />}
          {kind === 'text' && [30, 38, 24, 34].map((w, i) => <Block key={i} x={4} y={5 + i * 10} z={6} w={w} d={5} h={2} r={1.5} gap={0.5} tone={i ? 'mid' : 'lit'} />)}
          {kind === 'image' && (
            <>
              <Block x={5} y={5} z={6} w={36} d={36} h={2} r={2} gap={0.5} tone="mid" />
              <path d={soft([at(9, 37, 8), at(22, 14, 8), at(29, 26, 8), at(33, 20, 8), at(38, 37, 8)], 2)} style={{ fill: 'url(#block-lit)' }} />
              <ellipse cx={at(32, 11, 8)[0]} cy={at(32, 11, 8)[1]} rx="4.6" ry="2.5" fill="#f8f8f8" />
            </>
          )}
        </>
      )}
    </Scene>
  );
}
