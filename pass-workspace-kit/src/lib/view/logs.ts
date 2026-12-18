// Logs tab: filters, rows, details, footer.
import { LOG_COLOR } from '../engine/data';
import type { LogGroup, LogLine, LogSrc, WorkspaceState } from '../engine/types';
import { clock, pad, plural } from '../format';
import type { Derived } from './derive';

export type LogRowVM =
  | { key: string; isGroup: true; text: string; when: string }
  | {
      key: string; isGroup: false; id: number; text: string; tm: string; ms: string; lvl: string; lvlColor: string; lvlBg: string;
      src: string; srcColor: string; textColor: string; bg: string; edge: string; open: boolean; details: { k: string; v: string }[];
    };

/** Lines that report a finished step, in the words of the backend and the live engine. */
const DONE = /^(Finish ·|Done ·|Preview ready|Draft (ready|updated)|Merged PR|Production is live|Deployed v)/;

const inF = (k: LogSrc, e: LogLine) => k === 'all' || (k === 'pass' && (e.src === 'pass' || e.src === 'review')) || (k === 'agents' && e.src.indexOf('agent-') === 0) || (k === 'build' && (e.src === 'build' || e.src === 'checks')) || (k === 'deploy' && e.src === 'deploy');

const TAB_DOT: Partial<Record<LogSrc, string>> = {
  pass: LOG_COLOR.pass, agents: LOG_COLOR['agent-1'], build: LOG_COLOR.build, deploy: LOG_COLOR.deploy,
};

export function logLines(s: WorkspaceState) {
  return s.logs.filter((e): e is LogLine => !e.group);
}

export function logsView(s: WorkspaceState, d: Derived) {
  const lines = logLines(s);
  const agentOnly = s.logSrc.indexOf('agent-') === 0;
  const q = s.logQ.trim().toLowerCase();
  const match = (e: LogLine) => (agentOnly ? e.src === s.logSrc : inF(s.logSrc, e)) && (!s.logWarn || e.lvl !== 'info') && (!q || (e.text + ' ' + e.src + ' ' + (e.task || '')).toLowerCase().indexOf(q) >= 0);
  const rowsAll: ({ g: LogGroup } | { e: LogLine })[] = [];
  let pendingGroup: LogGroup | null = null, shown = 0;
  s.logs.forEach((e) => {
    if (e.group) { pendingGroup = e; return; }
    if (!match(e)) return;
    if (pendingGroup) { rowsAll.push({ g: pendingGroup }); pendingGroup = null; }
    rowsAll.push({ e }); shown++;
  });
  const logRows: LogRowVM[] = rowsAll.slice(-320).map((row) => {
    if ('g' in row) return { key: 'g' + row.g.id, isGroup: true, text: row.g.text, when: clock(row.g.t) };
    const e = row.e;
    const open = s.logOpen === e.id;
    const warn = e.lvl === 'warn', err = e.lvl === 'error';
    const done = !warn && !err && DONE.test(e.text);
    const details = ([
      ['message', e.text], ['request', e.reqLabel], ['task', e.task], ['file', e.file], ['branch', e.branch],
      ['time', new Date(e.t).toISOString().replace('T', ' ').slice(0, 23) + ' UTC'],
    ] as [string, string | undefined][]).filter(([, v]) => v).map(([k, v]) => ({ k, v: v as string }));
    return {
      key: 'l' + e.id, isGroup: false, id: e.id, text: e.text, tm: clock(e.t), ms: '.' + pad(new Date(e.t).getMilliseconds(), 3),
      lvl: e.lvl, lvlColor: err ? '#ff8589' : warn ? 'var(--warn)' : '#6cb6ff',
      lvlBg: err ? 'rgba(229,72,77,0.18)' : warn ? 'rgba(245,166,35,0.15)' : 'rgba(82,168,255,0.13)',
      src: e.src, srcColor: LOG_COLOR[e.src] || 'var(--muted)',
      textColor: err ? '#f4a5a7' : warn ? '#f5c46b' : done ? 'var(--ok)' : 'var(--text-2)',
      bg: open ? 'var(--surface-2)' : err ? 'rgba(229,72,77,0.07)' : warn ? 'rgba(245,166,35,0.06)' : 'transparent',
      edge: err ? 'var(--danger)' : warn ? 'var(--warn)' : open ? 'var(--accent)' : 'transparent',
      open, details,
    };
  });
  const logTabs = ([['all', 'All'], ['pass', 'Pass'], ['agents', 'Agents'], ['build', 'Build'], ['deploy', 'Deploy']] as [LogSrc, string][]).map(([k, label]) => {
    const on = s.logSrc === k || (k === 'agents' && agentOnly);
    return { key: k, label, dot: TAB_DOT[k], count: lines.filter((e) => inF(k, e)).length, bg: on ? 'var(--accent-soft)' : 'transparent', fg: on ? 'var(--accent-text)' : 'var(--muted)', countFg: on ? 'var(--accent-text)' : 'var(--subtle)' };
  });
  const warnCount = lines.filter((e) => e.lvl === 'warn').length;
  const errCount = lines.filter((e) => e.lvl === 'error').length;
  const filtered = s.logSrc !== 'all' || s.logWarn || q;
  const logFoot = filtered ? 'Showing ' + shown + ' of ' + plural(lines.length, 'line') : plural(lines.length, 'line') + ' · ' + plural(warnCount, 'warning') + ' · ' + plural(errCount, 'error');
  const streaming = d.busy;
  const tail = streaming ? { live: true, text: d.working.length ? 'Streaming from ' + plural(d.working.length, 'agent') : 'Streaming', color: 'var(--accent-text)' } : { live: false, text: 'Up to date', color: 'var(--muted)' };

  return {
    logQ: s.logQ, logTabs, logRows, noLogs: shown === 0, emptyAll: lines.length === 0, logFoot, tail, warnCount,
    logAgent: { on: agentOnly, name: agentOnly ? s.logSrc : '', color: LOG_COLOR[s.logSrc] || 'var(--muted)' },
    warnPressed: s.logWarn,
    warnBtn: s.logWarn ? { border: 'rgba(245,166,35,0.5)', bg: 'rgba(245,166,35,0.1)', fg: '#f5a623' } : { border: 'var(--line)', bg: 'transparent', fg: 'var(--muted)' },
  };
}
