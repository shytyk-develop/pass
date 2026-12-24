// What a change means for the site, read from its diff: words, colors, links and pictures. Only what the code says for
// certain is told; the rest is left to the code itself, which is always one click away.
import colors from 'tailwindcss/colors';
import type { DiffHunk, DiffSign } from '../engine/types';

export type Paint = { css: string; name: string };
/** A part of a sentence. `old` is gone, `new` has come, the rest has stayed. */
export type Word = { text: string; as?: 'old' | 'new' };
export type Edit =
  | { kind: 'text'; words: Word[]; /** The old and the new have little in common: they are better read one after another. */ apart?: { old: string; now: string } }
  | { kind: 'color'; what: string; from?: Paint; to?: Paint; times: number }
  | { kind: 'link'; from?: string; to?: string }
  | { kind: 'image'; name: string; path: string; gone: boolean };
export type FileKind = 'page' | 'styles' | 'image' | 'part' | 'text';

type Line = readonly [DiffSign, string];

// --- Files --------------------------------------------------------------------------------

const IMAGE = /\.(png|jpe?g|gif|webp|avif|svg|ico)$/i;
const MARKUP = /\.(html?|jsx|tsx|vue|svelte|astro|php|erb|ejs|hbs|njk|liquid|mdx)$/i;
const PROSE = /\.(md|mdx|txt)$/i;
const SCRIPT = /\.(m?[jt]s|cjs|json|ya?ml)$/i;
/** Written by tools: nobody reads the words in them. */
const MACHINE = /(^|\/)(package(-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|tsconfig[^/]*\.json|[^/]*\.config\.\w+|\.[^/]+)$|(^|\/)\.github\//;

/** SiteHeader → Site header */
const spaced = (name: string) => {
  const s = name.replace(/[-_.]+/g, ' ').replace(/([a-z\d])([A-Z])/g, '$1 $2').trim().toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/** What a file is on the site. The path stays next to it, so this may be short. */
export function fileOf(path: string): { name: string; kind: FileKind } {
  const base = path.split('/').pop() as string;
  const stem = base.replace(/\.\w+$/, '');
  if (IMAGE.test(path)) return { name: base, kind: 'image' };
  if (/\.(css|scss|sass|less|styl)$/i.test(path) || /^tailwind\.config\./.test(base)) return { name: /module/.test(base) ? spaced(stem.replace(/\.module$/, '')) + ' styles' : 'Styles', kind: 'styles' };
  const route = /(?:^|\/)app\/(.*?)(page|layout)\.[jt]sx?$/.exec(path)
    ?? /(?:^|\/)pages\/((?!_|api\/).*?)(\w*)\.(?:[jt]sx?|vue|astro|svelte|mdx?)$/.exec(path);
  const at = route ? (/^(page|layout|index)$/.test(route[2]) ? route[1] : route[1] + route[2]) : /\.html?$/i.test(path) ? stem.replace(/^index$/i, '') : null;
  if (at !== null) {
    if (route?.[2] === 'layout') return { name: 'Every page', kind: 'page' };
    const parts = at.split('/').filter((x) => x && !/^\(.*\)$/.test(x));
    if (!parts.length) return { name: 'Home page', kind: 'page' };
    return { name: parts.length === 1 && !/\[/.test(parts[0]) ? spaced(parts[0]) + ' page' : 'Page /' + parts.join('/'), kind: 'page' };
  }
  if (MACHINE.test(path)) return { name: base, kind: 'text' };
  if (MARKUP.test(path) && !PROSE.test(path)) return { name: spaced(stem), kind: 'part' };
  return { name: base, kind: 'text' };
}

// --- Words on the page --------------------------------------------------------------------

const ENTITY: Record<string, string> = {
  amp: '&', lt: '‹', gt: '›', quot: '"', apos: '’', nbsp: ' ', rsquo: '’', lsquo: '‘', ldquo: '“', rdquo: '”', mdash: '—', ndash: '–', hellip: '…', middot: '·', copy: '©', euro: '€', times: '×', rarr: '→', larr: '←',
};
const readable = (s: string) => s
  .replace(/&(#x?[\da-f]+|\w+);/gi, (all, e: string) => (e[0] === '#' ? String.fromCodePoint(/x/i.test(e[1]) ? parseInt(e.slice(2), 16) : Number(e.slice(1))) : ENTITY[e] ?? all))
  .replace(/\\(['"`])/g, '$1').replace(/\\n/g, ' ').replace(/\s+/g, ' ').trim();

const KEYWORD = /^(return|const|let|var|if|else|export|import|case|default|type|interface|async|await|function|class|new|throw|break|continue|from|null|undefined|true|false|use (client|server|strict))\b/;
/** Code that got between two tags, or a list of class names. */
const codelike = (s: string) => {
  if (/=>|===|!==|&&|\|\||[;{}]|\w\(|\$\{|^[)\],.:?]|::|\/\*|\+\+|\?\.|[[(=:&|]$/.test(s) || KEYWORD.test(s) || (/,$/.test(s) && s.split(' ').length < 4)) return true;
  if ((s.match(/\(/g)?.length ?? 0) !== (s.match(/\)/g)?.length ?? 0)) return true;
  if (/^(https?:|mailto:|tel:|\/|\.\/|#|@)\S*$/.test(s)) return true;
  const tokens = s.split(' ');
  return tokens.every((t) => !/[A-ZÀ-ÞА-Я]/.test(t)) && tokens.some((t) => /^!?-?[a-z\d]+[-:[/][\w[\]().:/%#-]+$/.test(t)) && !/[.!?,]$/.test(s) && tokens.every((t) => /^[!\w[\]().:/%#&>*='"-]+$/.test(t));
};
const says = (s: string) => /\p{L}{2}|\d/u.test(s) && !codelike(s);
/** On a line of its own a text must look like one: single lowercase words are attributes and variables. */
const sentence = (s: string) => says(s) && /\p{L}{2}/u.test(s) && !/[<>{}=[\]"`|]/.test(s) && (/^\p{Lu}/u.test(s) ? !/^\w+[,:]?$/.test(s) || /^\p{Lu}\p{Ll}+$/u.test(s) : s.split(' ').length > 2 && !/^(\w+, )+\w+,?$/.test(s));

const VISIBLE = 'title|label|text|name|heading|subheading|headline|subheadline|tagline|eyebrow|subtitle|description|desc|placeholder|caption|quote|question|answer|cta|body|content|summary|button|buttonText|copy|message|price|hours|note|q|a';
const STRING = `"((?:\\\\.|[^"\\\\])*)"|'((?:\\\\.|[^'\\\\])*)'|\`((?:\\\\.|[^\`\\\\$])*)\``;
const ATTR = new RegExp(`(?<![\\w-])(?:${VISIBLE})\\s*=\\s*\\{?\\s*(?:${STRING})`, 'g');
const PROP = new RegExp(`(?<![\\w-])["']?(?:${VISIBLE})["']?\\s*:\\s*(?:${STRING})`, 'g');
const ITEM = new RegExp(`^\\s*(?:${STRING}),?\\s*$`);

const bare = (code: string) => code
  .replace(/\{\s*\/\*[\s\S]*?\*\/\s*\}|<!--[\s\S]*?-->|\/\*[\s\S]*?\*\//g, ' ')
  .replace(/^\s*(\/\/|import\s|export\s.*\sfrom\s|\*).*$/gm, '');

function wordsIn(path: string, code: string): string[] {
  if (MACHINE.test(path) || /\.(css|scss|sass|less|styl)$/i.test(path)) return [];
  const out: string[] = [];
  const add = (raw: string | undefined, ok: (s: string) => boolean) => { const s = readable(raw ?? ''); if (s && ok(s)) out.push(s); };
  if (PROSE.test(path)) {
    let fenced = false;
    for (const raw of code.split('\n')) {
      if (/^\s*```/.test(raw)) { fenced = !fenced; continue; }
      const s = raw.replace(/^\s*(#{1,6}|[-*+]|\d+\.|>)\s+/, '').replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[*_`]{1,3}/g, '').trim();
      if (!fenced && !/^(import|export|---|<)/.test(s)) add(s, (x) => /\p{L}{2}/u.test(x));
    }
    return out;
  }
  const clean = bare(code);
  for (const re of [ATTR, PROP]) for (const m of clean.matchAll(re)) add(m[1] ?? m[2] ?? m[3], says);
  for (const raw of clean.split('\n')) { const m = ITEM.exec(raw); if (m) add(m[1] ?? m[2] ?? m[3], sentence); }
  if (!MARKUP.test(path) && SCRIPT.test(path)) return out;

  // Between the tags. What a page fills in by itself is shown as “…”.
  let page = clean
    .replace(/<(script|style)\b[\s\S]*?(<\/\1>|$)/gi, '<x>')
    .replace(/\{\s*(["'`])((?:(?!\1)[^{}$])*)\1\s*\}/g, '$2')
    .replace(/<\/?(b|strong|em|i|br|wbr|small|sup|sub|mark|u)(\s[^<>]*)?\/?>/gi, ' ')
    .replace(/=>/g, '⇒');
  for (let i = 0; i < 3; i++) page = page.replace(/\{\{?[^{}<>]*\}?\}/g, '…');
  const rest = page.replace(/>([^<>]+)(?=<)/g, (_, inner: string) => {
    add(inner.replace(/⇒/g, '=>'), (s) => s !== '…' && says(s) && (/\p{L}/u.test(s) || /\d/.test(s)));
    return '>';
  });
  // A long text whose tags are further away than the diff reaches. Its lines belong together.
  let run: string[] = [];
  const flush = () => { if (run.length) add(run.join(' '), sentence); run = []; };
  for (const raw of rest.split('\n')) {
    const s = readable(raw);
    if (sentence(s) && !/⇒/.test(s)) run.push(s); else flush();
  }
  flush();
  return out;
}

// --- Colors -------------------------------------------------------------------------------

type Tint = Paint & { what: string };
/** rgba(0, 0, 0, .55) → #000000 at 55% */
function called(css: string): string {
  const m = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)(?:[\s,/]+([\d.]+)(%?))?\s*\)$/i.exec(css);
  if (!m) return css.toLowerCase();
  const hex = '#' + m.slice(1, 4).map((v) => Math.min(255, +v).toString(16).padStart(2, '0')).join('');
  return m[4] === undefined ? hex : hex + ' at ' + Math.round(+m[4] * (m[5] ? 1 : 100)) + '%';
}
const HUES = 'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose';
const VALUE = '#(?:[\\da-f]{8}|[\\da-f]{6}|[\\da-f]{3,4})(?![\\w-])|(?:rgba?|hsla?|oklch|oklab|lch|lab)\\([^()]*\\)';
const TW = new RegExp(`(?<=^|[\\s"'\`])((?:[\\w-]+:)*)(bg|text|border|from|via|to|ring|fill|stroke|decoration|outline|divide|accent)-(?:\\[(${VALUE})\\]|(?:(${HUES})-(\\d{2,3})|(white|black)))(?:\\/(\\d{1,3}))?(?=$|[\\s"'\`])`, 'gi');
const DECL = /(?<![\w-])["']?(--[\w-]+|[a-zA-Z][\w-]*)["']?\s*[:=]\s*(["'`]?)([^;\n]*)/g;
const COLOR = new RegExp(VALUE, 'gi');
const SLOT: Record<string, string> = { bg: 'Background', text: 'Text', border: 'Border', divide: 'Border', outline: 'Border', ring: 'Ring', from: 'Gradient', via: 'Gradient', to: 'Gradient', fill: 'Fill', stroke: 'Line', decoration: 'Underline', accent: 'Accent' };
const WHEN: [RegExp, string][] = [[/hover/, ' on hover'], [/focus/, ' in focus'], [/active/, ' when pressed'], [/dark/, ' in dark mode']];

function slotOf(prop: string): string | null {
  if (prop.startsWith('--')) return prop;
  const p = prop.replace(/[A-Z]/g, (c) => '-' + c.toLowerCase());
  if (/^background/.test(p)) return 'Background';
  if (/^(color|caret-color|-webkit-text-fill-color)$/.test(p)) return 'Text';
  if (/^(border|outline)/.test(p)) return 'Border';
  if (/shadow/.test(p)) return 'Shadow';
  if (/^(fill|stop-color|flood-color|theme-color|content)$/.test(p)) return 'Fill';
  if (p === 'stroke') return 'Line';
  if (/^text-decoration/.test(p)) return 'Underline';
  return /colou?r|bg|accent|tint|shade|surface|brand|primary|secondary|ink|line/i.test(p) ? prop : null;
}

function tintsIn(code: string): Tint[] {
  const out: Tint[] = [];
  const clean = bare(code);
  const rest = clean.replace(TW, (_, when: string, slot: string, own: string, hue: string, step: string, plain: string, alpha: string) => {
    const shade = hue && (colors as unknown as Record<string, Record<string, string>>)[hue.toLowerCase()]?.[step];
    const solid = own ?? (plain ? (plain === 'white' ? '#ffffff' : '#000000') : shade);
    if (solid) {
      out.push({
        what: SLOT[slot] + (WHEN.find(([re]) => re.test(when))?.[1] ?? ''),
        css: alpha ? `color-mix(in oklab, ${solid} ${alpha}%, transparent)` : solid,
        name: (own ? called(own) : plain ?? hue + ' ' + step) + (alpha ? ' at ' + alpha + '%' : ''),
      });
    }
    return '';
  });
  for (const [, prop, , value] of rest.matchAll(DECL)) {
    const what = slotOf(prop);
    if (what) for (const [css] of value.matchAll(COLOR)) out.push({ what, css, name: called(css) });
  }
  return out;
}

// --- Links and pictures -------------------------------------------------------------------

const all = (code: string, re: RegExp) => [...bare(code).matchAll(re)].map((m) => m[1]);
const linksIn = (path: string, code: string) => (MARKUP.test(path) ? all(code, /(?<![\w-])(?:href|to)\s*=\s*\{?\s*["'`]([^"'`{}$]+)["'`]/g).filter((x) => x !== '#' && !/\.(css|ico|png|svg|webmanifest)$/.test(x)) : []);
const picturesIn = (code: string) => all(code, /["'`(]([^"'`()\s]+\.(?:png|jpe?g|gif|webp|avif|svg))["'`)]/gi);

// --- The look, in general words -----------------------------------------------------------

const LOOK: [name: string, css: RegExp, tw: RegExp][] = [
  ['spacing', /^(margin|padding|gap|row-gap|column-gap|inset|top|right|bottom|left)/, /^(-?m[trblxyse]?|p[trblxyse]?|gap(-[xy])?|space-[xy]|inset(-[xy])?|top|right|bottom|left)-/],
  ['text size', /^(font-size|line-height)$/, /^(text-(xs|sm|base|lg|\d?xl|\[)|leading-)/],
  ['font', /^(font|letter-spacing|text-(transform|align|wrap))/, /^(font-|tracking-|uppercase|capitalize|italic|text-(left|center|right|balance|pretty))/],
  ['corners', /radius/, /^rounded/],
  ['shadow', /shadow/, /^(drop-)?shadow/],
  ['size', /^(min-|max-)?(width|height|aspect-ratio)/, /^((min-|max-)?[wh]|size|aspect)-/],
  ['layout', /^(display|flex|grid|align|justify|place|position|order|float|overflow|z-index|column)/, /^((inline-)?(flex|grid|block)|hidden|(flex|grid|items|justify|place|self|content|order|col|row|overflow|z)-|absolute|relative|sticky|fixed)/],
  ['movement', /^(transition|animation|transform|translate|rotate|scale|opacity)/, /^(transition|animate|duration|ease|delay|-?(translate|rotate|scale)|opacity)/],
  ['borders', /^(border|outline)/, /^(border|divide|ring|outline)/],
];

function looksIn(path: string, code: string): string[] {
  const clean = bare(code);
  if (/\.(css|scss|sass|less|styl)$/i.test(path)) return [...clean.matchAll(/^\s*([a-z-]+)\s*:\s*([^;{}\n]+);?/gm)].filter(([, , v]) => !v.match(COLOR)).map(([, p, v]) => p + ':' + v.trim());
  if (!MARKUP.test(path)) return [];
  return [...clean.matchAll(/class(?:Name)?\s*=\s*\{?\s*["'`]([^"'`]*)["'`]/g)].flatMap(([, list]) => list.replace(TW, '').split(/\s+/).filter(Boolean).map((t) => '.' + t.replace(/^([\w-]+:)+/, '').replace(/^!/, '')));
}
const lookOf = (token: string) => (token[0] === '.' ? LOOK.find(([, , tw]) => tw.test(token.slice(1))) : LOOK.find(([, css]) => css.test(token.split(':')[0])))?.[0];

// --- Before and after ---------------------------------------------------------------------

/** What is only in one of the two lists. The same thing twice counts twice. */
function differ<T>(before: T[], after: T[], key: (x: T) => string): [gone: T[], come: T[]] {
  const left = new Map<string, number>();
  for (const x of after) left.set(key(x), (left.get(key(x)) ?? 0) + 1);
  const gone = before.filter((x) => { const n = left.get(key(x)) ?? 0; if (n) left.set(key(x), n - 1); return !n; });
  const kept = new Map<string, number>();
  for (const x of before) kept.set(key(x), (kept.get(key(x)) ?? 0) + 1);
  const come = after.filter((x) => { const n = kept.get(key(x)) ?? 0; if (n) kept.set(key(x), n - 1); return !n; });
  return [gone, come];
}

/** The longest run of words that both have, in order. A full stop that moved on is not a change. */
function common(before: string[], after: string[]): [number, number][] {
  const [a, b] = [before, after].map((list) => list.map((w) => w.replace(/(?<=.)[.,!?;:]+$/, '')));
  const best = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) best[i][j] = a[i] === b[j] ? best[i + 1][j + 1] + 1 : Math.max(best[i + 1][j], best[i][j + 1]);
  const out: [number, number][] = [];
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) out.push([i++, j++]); else if (best[i + 1][j] >= best[i][j + 1]) i++; else j++;
  }
  return out;
}
const likeness = (a: string, b: string) => { const x = a.split(' '), y = b.split(' '); return common(x, y).length / Math.max(x.length, y.length); };

/** Of a long stretch that stayed, only what is next to the change is worth reading. */
const NEAR = 7;
function trimmed(words: Word[]): Word[] {
  return words.map((w, i) => {
    const list = w.text.split(' '), first = i === 0, last = i === words.length - 1;
    if (w.as || list.length <= NEAR * (first || last ? 1.5 : 2.5)) return w;
    return { text: [...(first ? [] : list.slice(0, NEAR)), '…', ...(last ? [] : list.slice(-NEAR))].join(' ') };
  });
}

function proof(old: string, now: string): Extract<Edit, { kind: 'text' }> {
  const a = old.split(' '), b = now.split(' ');
  const same = common(a, b);
  const words: Word[] = [];
  const put = (list: string[], as?: Word['as']) => {
    if (!list.length) return;
    const last = words[words.length - 1];
    if (last && last.as === as) last.text += ' ' + list.join(' '); else words.push({ text: list.join(' '), as });
  };
  let i = 0, j = 0;
  for (const [x, y] of [...same, [a.length, b.length] as [number, number]]) {
    put(a.slice(i, x), 'old'); put(b.slice(j, y), 'new');
    if (x < a.length) put([b[y]]);
    i = x + 1; j = y + 1;
  }
  return same.length / Math.max(a.length, b.length) >= 0.4 ? { kind: 'text', words: trimmed(words) } : { kind: 'text', words, apart: { old, now } };
}

/** More than this is not compared one by one. */
const MANY = 60;

function pairs(gone: string[], come: string[]): Edit[] {
  const left = [...gone];
  const mate = new Map<number, string>();
  if (gone.length <= MANY && come.length <= MANY) {
    come.forEach((now, i) => {
      const scores = left.map((old) => likeness(old, now));
      const top = Math.max(...scores, 0);
      if (top > 0.3) mate.set(i, left.splice(scores.indexOf(top), 1)[0]);
    });
  }
  // As many went as came, in the same place: one stands for the other.
  const inTurn = come.length - mate.size === left.length;
  const out = come.map((now, i): Edit => {
    const old = mate.get(i) ?? (inTurn ? left.shift() : undefined);
    return old === undefined ? { kind: 'text', words: [{ text: now, as: 'new' }] } : proof(old, now);
  });
  return [...out, ...left.map((old): Edit => ({ kind: 'text', words: [{ text: old, as: 'old' }] }))];
}

// --- Putting it together ------------------------------------------------------------------

/** One changed place: lines that went and lines that came, with nothing in between. */
type Spot = { old: string[]; now: string[] };
type Part = { old: string; now: string; spots: Spot[] };

/** The parts of the file that the diff shows, as they were and as they are. */
function partsOf(lines: Line[]): Part[] {
  const runs: Line[][] = [[]];
  for (const line of lines) if (line[0] === '@') runs.push([]); else runs[runs.length - 1].push(line);
  return runs.filter((run) => run.length).map((run) => {
    const spots: Spot[] = [];
    run.forEach(([sign, text], i) => {
      if (sign === ' ') return;
      if (!i || run[i - 1][0] === ' ') spots.push({ old: [], now: [] });
      spots[spots.length - 1][sign === '-' ? 'old' : 'now'].push(text);
    });
    return { old: run.filter(([s]) => s !== '+').map(([, t]) => t).join('\n'), now: run.filter(([s]) => s !== '-').map(([, t]) => t).join('\n'), spots };
  });
}

type Written = { raw: string; line: string }[];
const written = (lines: string[]): Written => lines.map((raw) => ({ raw: readable(raw), line: readable(raw.replace(/<[^<>]*>?/g, ' ')) })).filter((x) => x.line);
/** Whether a text, or a line of it, is written in these lines. */
const holds = (lines: Written, text: string) => lines.some(({ raw, line }) => raw.includes(text) || line.includes(text) || (line.length > 3 && text.includes(line)));

type Color = Extract<Edit, { kind: 'color' }>;
const paint = (t: Tint | undefined): Paint | undefined => t && { css: t.css, name: t.name };

/** Which color took the place of which. Lines that are alike are compared with each other first. */
function recolored(spot: Spot): Omit<Color, 'times'>[] {
  const read = (lines: string[]) => lines.map((line) => ({ line: line.trim(), tints: tintsIn(line) })).filter((x) => x.tints.length);
  const old = read(spot.old), now = read(spot.now);
  const out: Omit<Color, 'times'>[] = [];
  const gone: Tint[] = [], come: Tint[] = [];
  const match = (a: Tint[], b: Tint[]) => {
    const [g, c] = differ(a, b, (t) => t.what + t.css);
    for (const to of c) {
      const k = g.findIndex((x) => x.what === to.what);
      if (k < 0) come.push(to); else out.push({ kind: 'color', what: to.what, from: paint(g.splice(k, 1)[0]), to: paint(to) });
    }
    gone.push(...g);
  };
  const few = old.length <= MANY && now.length <= MANY;
  for (const x of now) {
    const scores = few ? old.map((o) => likeness(o.line, x.line)) : [];
    const top = Math.max(...scores, 0);
    match(top >= 0.3 ? old.splice(scores.indexOf(top), 1)[0].tints : [], x.tints);
  }
  for (const o of old) gone.push(...o.tints);
  // What is left over is a pair only when there is no doubt.
  for (const what of new Set([...gone, ...come].map((t) => t.what))) {
    const g = gone.filter((t) => t.what === what), c = come.filter((t) => t.what === what);
    if (g.length === 1 && c.length === 1) out.push({ kind: 'color', what, from: paint(g[0]), to: paint(c[0]) });
    else out.push(...c.map((t) => ({ kind: 'color' as const, what, to: paint(t) })), ...g.map((t) => ({ kind: 'color' as const, what, from: paint(t) })));
  }
  return out;
}

export type Edits = { edits: Edit[]; /** Other things about the look that changed. */ also: string[] };
const id = (x: string) => x;
const LONG = 1200;

function read(hunk: DiffHunk): Edits {
  const { file } = hunk;
  if (IMAGE.test(file)) return { edits: [{ kind: 'image', name: file.split('/').pop() as string, path: file, gone: hunk.is === 'gone' }], also: [] };
  // A line this long was written by a tool, for browsers.
  const parts = partsOf(hunk.lines.map(([sign, text]) => [sign, text.length > LONG ? '' : text]));
  /** What went and what came in each part. What went in one place and came back in another has only moved. */
  const diff = (find: (code: string) => string[]) => {
    const each = parts.map((p) => differ(find(p.old), find(p.now), id));
    const [gone, come] = differ(each.flatMap(([g]) => g), each.flatMap(([, c]) => c), id);
    const take = (list: string[], from: string[]) => list.filter((x) => { const k = from.indexOf(x); if (k < 0) return false; from.splice(k, 1); return true; });
    return each.map(([g, c]) => [take(g, gone), take(c, come)] as const);
  };

  const texts = diff((code) => wordsIn(file, code)).flatMap(([gone, come], n) => {
    if (!gone.length && !come.length) return [];
    const spots = parts[n].spots.map((x) => ({ old: written(x.old), now: written(x.now) }));
    const placed = (side: keyof Spot, list: string[]) => list.map((text) => ({ text, at: spots.findIndex((x) => holds(x[side], text)) }));
    const [old, now] = [placed('old', gone), placed('now', come)];
    const on = (list: typeof old, i: number) => list.filter((x) => x.at === i).map((x) => x.text);
    return [...spots.keys(), -1].flatMap((i) => pairs(on(old, i), on(now, i)));
  });

  const tints = new Map<string, Color>();
  const colored = parts.flatMap((p) => p.spots.flatMap(recolored));
  for (const c of [...colored.filter((x) => x.from && x.to), ...colored.filter((x) => !x.from || !x.to)]) {
    const key = [c.what, c.from?.css, c.to?.css].join('|');
    const had = tints.get(key);
    if (had) had.times++; else tints.set(key, { ...c, times: 1 });
  }

  const links = diff((code) => linksIn(file, code)).flatMap(([gone, come]): Edit[] => [
    ...come.map((to, i): Edit => ({ kind: 'link', from: gone[i], to })), ...gone.slice(come.length).map((from): Edit => ({ kind: 'link', from })),
  ]);
  const pictures = diff(picturesIn).flatMap(([gone, come]): Edit[] => (come.length ? come : gone).map((path) => ({ kind: 'image', name: path.split('/').pop() as string, path, gone: !come.length })));
  const looks = parts.flatMap((p) => differ(looksIn(file, p.old), looksIn(file, p.now), id).flat());
  const once = new Set<string>();
  return {
    edits: [...texts, ...pictures, ...tints.values(), ...links].filter((e) => { const k = JSON.stringify(e); return !once.has(k) && once.add(k); }),
    also: LOOK.map(([name]) => name).filter((name) => looks.some((x) => lookOf(x) === name)),
  };
}

const known = new WeakMap<DiffHunk, Edits>();
export function editsOf(hunk: DiffHunk): Edits {
  let got = known.get(hunk);
  if (!got) known.set(hunk, got = read(hunk));
  return got;
}
