'use client';
import { useMemo, useState } from 'react';
import type { DiffHunk, DiffSign } from '@/lib/engine/types';
import { useColors, type Token } from '@/lib/highlight';
import { MONOKAI } from '@/lib/monokai';
import { useFit } from '../Fold';

type Row = {
  sign: DiffSign; text: string; no?: number;
  /** Where its colors are: the piece of code, and the line in it. */ at?: [piece: number, line: number];
  /** The words that differ from the line it stands for. */ marks?: Span[];
};

/** So many lines are shown at first: the changed ones, each with a neighbor. */
const FIRST = 18;
/** A longer line was written by a tool. */
const LONG = 600;
const TAB = '  ';

type Span = [from: number, to: number];
/** So much work is worth it to find the words that differ. */
const WORK = 40000;

/** The words that two lines do not share, on either side, and how alike the lines are. */
function between(a: string, b: string): { like: number; marks: [Span[], Span[]] } {
  const [x, y] = [a, b].map((line) => line.match(/\s+|[\w-]+|[^\s\w]/g) ?? []);
  if (!x.length || !y.length || x.length * y.length > WORK) return { like: 0, marks: [[], []] };
  const best = Array.from({ length: x.length + 1 }, () => new Uint32Array(y.length + 1));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) best[i][j] = x[i] === y[j] ? best[i + 1][j + 1] + x[i].trim().length : Math.max(best[i + 1][j], best[i][j + 1]);
  const marks: [Span[], Span[]] = [[], []];
  const at = [0, 0];
  const pass = (side: 0 | 1, word: string, differs: boolean) => {
    const from = at[side], to = (at[side] += word.length), last = marks[side].at(-1);
    if (!differs || !word.trim()) return;
    // Words that stand next to each other are one change.
    if (last && !(side ? b : a).slice(last[1], from).trim()) last[1] = to; else marks[side].push([from, to]);
  };
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { pass(0, x[i++], false); pass(1, y[j++], false); }
    else if (j >= y.length || (i < x.length && best[i + 1][j] >= best[i][j + 1])) pass(0, x[i++], true);
    else pass(1, y[j++], true);
  }
  return { like: (2 * best[0][0]) / Math.max(1, a.replace(/\s/g, '').length + b.replace(/\s/g, '').length), marks };
}

/** Which new line stands for which old one, in the order they have, and what differs in the two. */
function marksOf(old: string[], now: string[]): [Span[][], Span[][]] {
  const out: [Span[][], Span[][]] = [[], []];
  if (old.length * now.length > 900) return out;
  let next = 0;
  old.forEach((line, i) => {
    let found = -1, top = 0.5, marks: [Span[], Span[]] | undefined;
    for (let j = next; j < now.length; j++) {
      const got = between(line, now[j]);
      if (got.like > top) { top = got.like; found = j; marks = got.marks; }
    }
    if (!marks) return;
    [out[0][i], out[1][found]] = marks;
    next = found + 1;
  });
  return out;
}

/** The rows, and the code they are from: each part of the diff as it was and as it is, for these two have their own colors. */
function rowsOf(lines: DiffHunk['lines']): { rows: Row[]; pieces: string[][] } {
  const rows: Row[] = [], pieces: string[][] = [[], []];
  let no = NaN;
  const place = (now: boolean, text: string): Row['at'] => { const piece = pieces.length - (now ? 1 : 2); pieces[piece].push(text); return [piece, pieces[piece].length - 1]; };
  const clean = (text: string) => text.replace(/\t/g, TAB);
  for (let i = 0; i < lines.length;) {
    const [sign, raw] = lines[i];
    if (sign === '@') {
      no = raw ? Number(raw) : NaN;
      if (i) { rows.push({ sign, text: '' }); pieces.push([], []); }
      i++;
    } else if (sign === ' ') {
      const text = clean(raw);
      place(false, text);
      rows.push({ sign, text, no: no++, at: place(true, text) });
      i++;
    } else {
      const take = (want: DiffSign) => { const from = i; while (lines[i]?.[0] === want) i++; return lines.slice(from, i).map(([, t]) => clean(t)); };
      const old = take('-'), now = take('+');
      const [gone, come] = marksOf(old, now);
      old.forEach((text, k) => rows.push({ sign: '-', text, at: place(false, text), marks: gone[k] }));
      now.forEach((text, k) => rows.push({ sign: '+', text, no: no++, at: place(true, text), marks: come[k] }));
    }
  }
  return { rows, pieces };
}

/** Only what has changed, with one line around it. */
function closeUp(rows: Row[]): Row[] {
  const out: Row[] = [];
  let cut = false;
  rows.forEach((row, i) => {
    const near = [rows[i - 1], row, rows[i + 1]].some((x) => x && (x.sign === '+' || x.sign === '-'));
    if (row.sign === '@' || !near || (row.sign === ' ' && !row.text.trim())) { cut = true; return; }
    if (cut && out.length) out.push({ sign: '@', text: '' });
    cut = false;
    out.push(row);
  });
  return out;
}

/** The tokens of a line from `start` on, cut where a mark begins or ends. */
function cut(tokens: Token[], start: number, marks: Span[] = []): (Token & { on: boolean })[] {
  const edges = [start, ...marks.flat()];
  const out: (Token & { on: boolean })[] = [];
  let at = 0;
  for (const t of tokens) {
    const stops = [at, ...edges.filter((e) => e > at && e < at + t.text.length), at + t.text.length].sort((a, b) => a - b);
    for (let i = 1; i < stops.length; i++) {
      if (stops[i] <= start) continue;
      out.push({ text: t.text.slice(stops[i - 1] - at, stops[i] - at), color: t.color, on: marks.some(([from, to]) => stops[i - 1] >= from && stops[i] <= to) });
    }
    at += t.text.length;
  }
  return out;
}

/** What has gone is gray and has lost its colors: only what is there now is read as code. */
const LOOK = {
  '+': { back: 'rgba(166,226,46,0.055)', mark: 'rgba(166,226,46,0.2)', edge: MONOKAI.green },
  '-': { back: 'rgba(249,38,114,0.06)', mark: 'rgba(249,38,114,0.2)', edge: MONOKAI.pink },
  ' ': { back: undefined, mark: undefined, edge: undefined },
};
const GONE = '#918d86', GONE_MARK = '#ff9dbe';

/** Rows that belong together: what has gone, what has come, or what was left alone. */
function groupsOf(rows: Row[]): { sign: DiffSign; rows: Row[] }[] {
  const out: { sign: DiffSign; rows: Row[] }[] = [];
  for (const row of rows) { const last = out.at(-1); if (last && last.sign === row.sign) last.rows.push(row); else out.push({ sign: row.sign, rows: [row] }); }
  return out;
}

/** A name like “bg-blue-600” stays in one piece at the end of a line. A very long one may not. */
const whole = (text: string) => text.split(/(\s+)/).map((word, i) => (i % 2 || word.length > 32 || !word.includes('-') ? word : <span key={i} className="whitespace-nowrap">{word}</span>));

/** The changed code, in the colors of its language. Long lines go on below, so nothing is out of sight. */
export function Code({ path, lines, fresh }: { path: string; lines: DiffHunk['lines']; /** The file is new: then all of it is, and nothing has to be told apart. */ fresh: boolean }) {
  const [all, setAll] = useState(false);
  const box = useFit<HTMLDivElement>(all);
  const { rows, pieces, near } = useMemo(() => { const got = rowsOf(lines); return { ...got, near: closeUp(got.rows) }; }, [lines]);
  const list = all ? rows : near.slice(0, FIRST);
  // As far as it is on screen: a grammar takes its time with thousands of lines.
  const reach = pieces.map(() => 0);
  for (const { at } of list) if (at) reach[at[0]] = Math.max(reach[at[0]], at[1] + 1);
  const colors = useColors(path, pieces.map((x, i) => x.slice(0, reach[i]).join('\n')));
  const margin = Math.min(...list.filter((x) => x.text.trim()).map((x) => /^ */.exec(x.text)?.[0].length ?? 0), 80);
  const digits = String(Math.max(0, ...list.map((x) => x.no || 0))).length;
  const code = rows.filter((x) => x.sign !== '@').length;
  const shown = list.filter((x) => x.sign !== '@').length;

  const line = ({ sign, text, no, at, marks }: Row, i: number) => {
    const lead = /^ */.exec(text)?.[0].length ?? 0;
    const short = text.length > LONG ? text.slice(0, LONG) + '…' : text;
    const old = sign === '-';
    const tokens = (!old && at && short === text && colors[at[0]]?.[at[1]]) || [{ text: short }];
    return (
      <div key={i} className="code-row flex py-[1px]">
        <span className="flex-none text-right text-[#565656] select-none" style={{ width: `calc(${digits}ch + 6px)` }} aria-hidden="true">{no || ''}</span>
        <span className="flex-none w-[32px] text-center select-none" style={{ color: sign === '@' ? undefined : LOOK[sign].edge }} aria-hidden="true">{i || fresh || sign === ' ' ? '' : old ? '−' : '+'}</span>
        <span className="sr-only">{sign === '+' ? 'Added: ' : old ? 'Removed: ' : ''}</span>
        <span className="min-w-0 flex-1 whitespace-pre-wrap [overflow-wrap:anywhere]" style={{ paddingLeft: `${Math.max(0, lead - margin) + 2}ch`, textIndent: '-2ch' }}>
          {cut(tokens, lead, marks).map((t, k) => (
            <span key={k} className={t.on ? 'code-mark' : undefined} style={{ color: old ? (t.on ? GONE_MARK : undefined) : t.color, background: t.on && sign !== '@' ? LOOK[sign].mark : undefined }}>{whole(t.text)}</span>
          ))}
          {!text.trim() && ' '}
        </span>
      </div>
    );
  };

  return (
    <div ref={box} data-keep role="group" aria-label={'Code of ' + path} className="overflow-hidden mono mt-[14px] p-[8px] rounded-[14px] border border-line-soft flex flex-col text-[12.5px] leading-[20px]" style={{ background: MONOKAI.bg, color: MONOKAI.text }}>
      {groupsOf(list).map(({ sign, rows: some }, i, parts) => (sign === '@'
        ? <div key={i} className="mt-[12px] mb-[4px] mx-[8px] h-px bg-line-soft" />
        : <div key={i} className={'px-[8px] rounded-[8px] ' + (sign === ' ' ? 'opacity-60' : 'py-[5px]') + (!i ? '' : sign === '+' && parts[i - 1].sign === '-' ? ' mt-[2px]' : ' mt-[8px]')} style={{ background: fresh ? undefined : LOOK[sign].back, color: sign === '-' ? GONE : undefined }}>{some.map(line)}</div>
      ))}
      {(all || shown < code) && (
        <button onClick={() => setAll(!all)} aria-expanded={all} className="ease mt-[8px] h-[32px] rounded-[8px] border-0 bg-transparent font-sans text-[13px] text-muted hover:text-text hover:bg-surface">
          {all ? 'Only what changed' : near.length > FIRST ? `Show all ${code} lines` : 'Show the lines around'}
        </button>
      )}
    </div>
  );
}
