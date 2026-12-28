// Where everything in the drawing of an audit is: the logo in the middle, the sources on the left, the sites that they
// name on the right, the questions from above and the pages from below. In pixels, for the width that there is.

export const HEIGHT = 244;
export const MIDDLE = HEIGHT / 2;
/** Of the logo from its middle: to its sides, and up and down. The numbers come from the viewBox in lib/logo-shape.ts. */
const LOGO_SCALE = 0.2935;
export const LOGO_MIDDLE = { x: 626, y: 603 };
const HALF = 76;
const GAP = 3;
/** From one end of a wire to the next: on the outside, and where they meet the logo. */
const APART = 44, NEAR = 13;
/** The wires, at their longest and at their shortest. */
const LEFT = [116, 20] as const, RIGHT = [98, 20] as const;
const ROUND = 10;
/** From the end of a wire on the right to its number, and from there to the name. */
const TO_NUMBER = 12;
export const TO_NAME = 28;
const EDGE = 28, TIGHT = 16;
/** Below this width the label on the left goes: the log says the same. */
const LABEL_FROM = 520, LABEL = 132;
/** Below this width the drawing goes closer to the edges. */
const ROOMY = 640;
/** Between these widths the logo grows from its smallest size to its full one: the names keep theirs. */
const SMALL = [366, 460] as const, SMALLEST = 0.62;
const LETTER = 7.9; // of the names, at 14px

export type Wire = { d: string; y: number };

/** Out of a level line into another one, round at both corners. `xm`: where it goes up or down. A straight one is written
 *  the same way, so that each can turn into the other. */
export function bend(x0: number, y0: number, x1: number, y1: number, xm: number): string {
  const dy = y1 - y0;
  const r = Math.min(ROUND, Math.abs(dy) / 2, Math.abs(xm - x0), Math.abs(x1 - xm));
  const way = Math.sign(x1 - x0), v = Math.sign(dy);
  return `M${x0} ${y0}H${xm - way * r}Q${xm} ${y0} ${xm} ${y0 + v * r}V${y1 - v * r}Q${xm} ${y1} ${xm + way * r} ${y1}H${x1}`;
}

/** So many ends around the middle, in a room that five of them fill. */
const spread = (n: number, i: number, apart: number) => (i - (n - 1) / 2) * Math.min(apart, n > 1 ? (4 * apart) / (n - 1) : apart);

/** `sources`, `sites`: how many. `names`: of the sites, as they are written. */
export function shape(width: number, sources: number, sites: number, names: string[]) {
  const scale = SMALLEST + (1 - SMALLEST) * Math.min(1, Math.max(0, (width - SMALL[0]) / (SMALL[1] - SMALL[0])));
  const half = HALF * scale + GAP;
  const edge = width < ROOMY ? TIGHT : EDGE;
  const text = Math.max(80, ...names.map((n) => Math.ceil(n.length * LETTER)));
  /** What stands beside the wires. */
  const rest = edge + 2 * half + TO_NUMBER + TO_NAME + text + TIGHT;
  const label = width >= LABEL_FROM && rest + LABEL + LEFT[1] + RIGHT[1] <= width;
  const beside = edge + (label ? LABEL : 0);
  // First the wires give way, then the names.
  const short = Math.max(0, rest + beside - edge + LEFT[0] + RIGHT[0] - width);
  const share = Math.min(1, short / (LEFT[0] - LEFT[1] + RIGHT[0] - RIGHT[1]));
  const left = LEFT[0] - share * (LEFT[0] - LEFT[1]), right = RIGHT[0] - share * (RIGHT[0] - RIGHT[1]);
  const most = width - (half + right + TO_NUMBER + TO_NAME + text + TIGHT);
  const x = Math.round(Math.max(beside + left + half, Math.min(width / 2, most)));

  const wire = (side: 1 | -1, n: number, i: number, length: number): Wire => {
    const far = spread(n, i, APART), near = spread(n, i, NEAR);
    const start = x + side * half, end = start + side * length;
    // The outer ones turn first, seen from the logo: so none crosses another.
    const rank = Math.max(0, Math.ceil(Math.abs(i - (n - 1) / 2)) - 1);
    const turn = start + side * Math.max(6, length * 0.38 - rank * Math.min(14, (length * 0.3) / Math.max(1, n / 2 - 1)));
    const y = MIDDLE + far;
    return side < 0 ? { d: bend(end, y, start, MIDDLE + near, turn), y } : { d: bend(start, MIDDLE + near, end, y, turn), y };
  };
  const line = (n: number, i: number) => x + (i - (n - 1) / 2) * scale * Math.min(14, 112 / Math.max(1, n - 1));
  const number = x + half + right + TO_NUMBER;
  return {
    x, scale: LOGO_SCALE * scale, label: label ? x - half - left - 14 : null, number, room: width - number - TO_NAME - TIGHT,
    left: Array.from({ length: sources }, (_, i) => wire(-1, sources, i, left)), right: Array.from({ length: sites }, (_, i) => wire(1, sites, i, right)),
    top: (n: number, i: number) => `M${line(n, i)} 0V${MIDDLE}`, bottom: (n: number, i: number) => `M${line(n, i)} ${HEIGHT}V${MIDDLE}`,
  };
}
