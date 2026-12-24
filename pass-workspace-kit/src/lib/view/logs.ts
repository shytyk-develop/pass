// Logs window: filters, rows, details.
import { isAgent, isScripted, whoOf } from '../engine/data';
import type { LogEntry, LogGroup, LogLevel, LogLine, LogSrc, WorkspaceState } from '../engine/types';
import { clock, plural } from '../format';

export type LogRowVM =
  | { key: string; isGroup: true; text: string; when: string }
  | {
      key: string; isGroup: false; id: number; parts: LogPart[]; when: string; lvl: LogLevel;
      /** Who says it. Empty when the line before is by the same one. */ who: string;
      /** A step was finished: these are the lines to find one's way by. */ done: boolean;
      open: boolean; details: { k: string; v: string; href?: string }[];
    };

/** `tone`: what one looks for in a line is brighter than the words around it, and what only divides is darker. */
export type LogPart = { text: string; tone?: 'bright' | 'dark' };
const BRIGHT = [
  /“(?:[^“”]|“[^“”]*”)*”?|"[^"]*"/, // a quote
  /(?<![\w.])\+\d+(?![\d.:])/, // lines added
  /(?<![\w.])[−-]\d+(?![\d.:-])/, // lines removed
  /\b(?:draft|pass|production)\/[\w./-]*\w/, // a branch
  /(?:PR )?#\d+|\bv\d+(?:\.\d+)*\b/, // a request or a version
  /\b(?=[a-f]*\d)(?=\d*[a-f])[0-9a-f]{6,40}\b/, // a commit
  /(?:https?:\/\/)?\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?::\d+)?(?:\/[\w./#?=&%-]*)?|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?|\blocalhost(?::\d+)?|(?:[\w@()[\]-]+\/)+[\w.()[\]-]+/, // an address or a file
  /(?<![\w-])\d+(?:[.:]\d+)*(?: ?(?:ms|s|min|h|kB|KB|MB|%))?(?![\w/])/, // a number
];
const DIVIDES = / · |←|→/;
const KIND = new RegExp('(' + DIVIDES.source + ')|' + BRIGHT.map((re) => re.source).join('|'), 'g');

export function partsOf(text: string): LogPart[] {
  const out: LogPart[] = [];
  let end = 0;
  for (const m of text.matchAll(KIND)) {
    if (m.index > end) out.push({ text: text.slice(end, m.index) });
    out.push({ text: m[0], tone: m[1] ? 'dark' : 'bright' });
    end = m.index + m[0].length;
  }
  if (end < text.length) out.push({ text: text.slice(end) });
  return out;
}

/** Lines that report a finished step, in the words of the backend and the live engine. */
const DONE = /^(Project downloaded|\S+ finished$|Finish ·|Done ·|Preview ready|Draft (ready|updated)|Merged PR|Production is live|Deployed v)/;

const inF = (k: LogSrc, e: LogLine) => k === 'all' || (k === 'pass' && (e.src === 'pass' || e.src === 'review')) || (k === 'agents' && isAgent(e.src)) || (k === 'build' && (e.src === 'build' || e.src === 'checks')) || (k === 'deploy' && e.src === 'deploy');

/** `openId`: the line that shows its details. */
export type LogFilter = { src: LogSrc; q: string; warn: boolean; openId: number | null };

/** The lines that pass the filter, under the headings they belong to. */
export function logRowsOf(logs: LogEntry[], { src, q: typed, warn: warnOnly, openId }: LogFilter) {
  const q = typed.trim().toLowerCase();
  const match = (e: LogLine) => (isAgent(src) ? e.src === src : inF(src, e)) && (!warnOnly || e.lvl !== 'info') && (!q || (e.text + ' ' + e.src + ' ' + (e.task || '')).toLowerCase().indexOf(q) >= 0);
  const rowsAll: ({ g: LogGroup } | { e: LogLine })[] = [];
  let pendingGroup: LogGroup | null = null;
  logs.forEach((e) => {
    if (e.group) { pendingGroup = e; return; }
    if (!match(e)) return;
    if (pendingGroup) { rowsAll.push({ g: pendingGroup }); pendingGroup = null; }
    rowsAll.push({ e });
  });
  let last = '';
  return rowsAll.slice(-320).map((row): LogRowVM => {
    if ('g' in row) { last = ''; return { key: 'g' + row.g.id, isGroup: true, text: row.g.text.replace(/^Request #\d+ · /, '').replace(/^Deploy v\d+$/, 'Going live'), when: clock(row.g.t) }; }
    const e = row.e;
    const who = e.src === last ? '' : whoOf(e.src);
    last = e.src;
    // An address is of no use in the middle of a line that is cut off.
    const href = /https?:\/\/\S+/.exec(e.text)?.[0];
    const text = href ? e.text.replace(href, '').replace(/[\s·:]+$/, '') || href : e.text;
    const details = ([
      ['Link', href], ['Task', e.task], ['File', e.file], ['Branch', e.branch], ['Request', e.reqLabel],
      ['Time', new Date(e.t).toISOString().replace('T', ' ').slice(0, 23) + ' UTC'],
    ] as [string, string | undefined][]).filter(([, v]) => v).map(([k, v]) => ({ k, v: v as string, href: k === 'Link' ? v : undefined }));
    return {
      key: 'l' + e.id, isGroup: false, id: e.id, when: clock(e.t), lvl: e.lvl,
      // A line about trouble has one color, that of the trouble.
      parts: e.lvl === 'info' ? partsOf(text) : [{ text }], who, done: e.lvl === 'info' && DONE.test(e.text), open: openId === e.id, details,
    };
  });
}

/** The log of the open request, with the changes to its draft and its release. */
export function requestLogs(s: WorkspaceState): LogEntry[] {
  const { request } = s;
  if (!request) return [];
  let mine = false, on = false;
  return s.logs.filter((e) => {
    if (e.group) {
      if (e.text.startsWith('Request #')) mine = e.text.startsWith('Request #' + request.id + ' · ');
      on = mine && !e.text.startsWith('Rollback ');
    }
    return on;
  });
}

/** “2 errors”. Empty while all is well. */
function troublesOf(lines: LogLine[]): string {
  const count = (lvl: LogLevel) => lines.filter((e) => e.lvl === lvl).length;
  const errors = count('error'), warnings = count('warn');
  if (errors && warnings) return plural(errors + warnings, 'problem');
  return errors ? plural(errors, 'error') : warnings ? plural(warnings, 'warning') : '';
}

/** The name of the agent, when there is only one. */
function agentsIn(logs: LogEntry[]): string {
  const all = new Set(logs.flatMap((e) => (!e.group && isAgent(e.src) ? e.src : [])));
  const [one] = all;
  return all.size === 1 && !isScripted(one) ? whoOf(one) : 'Agents';
}

export function logsView(s: WorkspaceState) {
  const mine = requestLogs(s);
  const logs = s.logAll ? s.logs : mine;
  const lines = logs.filter((e): e is LogLine => !e.group);
  const agentOnly = isAgent(s.logSrc);
  const sources = ([['all', 'All'], ['pass', 'Pass'], ['agents', agentsIn(s.logs)], ['build', 'Build'], ['deploy', 'Hosting']] as [LogSrc, string][]).map(([key, label]) => ({
    key, label: key === 'agents' && agentOnly ? whoOf(s.logSrc) : label,
    on: s.logSrc === key || (key === 'agents' && agentOnly), some: lines.some((e) => inF(key, e)),
  })).filter((x) => x.some || x.on);
  return {
    rows: logRowsOf(logs, { src: s.logSrc, q: s.logQ, warn: s.logWarn, openId: s.logOpen }),
    sources, empty: !lines.length, troubles: troublesOf(lines), q: s.logQ, warn: s.logWarn, all: s.logAll, reading: s.logOpen !== null,
    /** There is more than the open request. */ more: mine.length < s.logs.length,
    /** Changes when other lines are asked for. */ asked: [s.logAll, s.logSrc, s.logWarn, s.logQ].join('|'),
  };
}
