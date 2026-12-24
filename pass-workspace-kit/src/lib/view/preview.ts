import { ENGINE, SITE } from '../config';
import type { WorkspaceState } from '../engine/types';
import { ago } from '../format';
import type { Derived } from './derive';

export function previewView(s: WorkspaceState, d: Derived) {
  const { draftOn, busy: working, reviewing, hasDraftChanges } = d;
  const busy = working && !s.shipping; // the checks ran on the draft before it was approved
  const liveUrl = s.prodUrl;
  const draftUrl = s.previewUrl;
  const url = draftOn ? (draftUrl || liveUrl) : liveUrl;
  const caption = draftOn
    ? (hasDraftChanges ? 'Draft · not visible to visitors' : 'Draft is the same as the live site right now')
    : s.version ? 'Live site · what visitors see now · v' + s.version : 'Live site · what visitors see now';

  const checks = s.checks.map((ck, i) => {
    const run = ck.status === 'run' || (busy && i === 0 && ck.status === 'idle');
    const wait = ck.status === 'wait' || (busy && i > 0 && ck.status === 'idle');
    const pass = ck.status === 'pass' || (!busy && ck.status === 'idle' && s.version > 0);
    const fail = ck.status === 'fail';
    const detail = run ? (ck.detail && ck.detail !== '—' ? ck.detail : 'running…') : wait ? 'waiting' : ck.detail;
    return {
      name: ck.name,
      sep: i === 0 ? '0' : '1px solid var(--line-soft)',
      pass: pass && !busy,
      run: !!run && busy,
      wait: !!wait && busy,
      fail,
      detail,
      color: run ? 'var(--accent-text)' : wait ? 'var(--subtle)' : fail ? 'var(--danger)' : 'var(--muted)',
    };
  });
  const checksFor = busy ? 'running on draft' : reviewing || s.shipping ? 'passed on draft' : s.version ? 'passed on v' + s.version : 'idle';
  const checksColor = busy ? 'var(--accent-text)' : reviewing || s.shipping ? 'var(--accent-text)' : s.version ? 'var(--ok)' : 'var(--muted)';

  const deploys = s.deployments.slice(0, 4).map((dp, i) => ({
    v: dp.v, label: 'v' + dp.v, title: dp.title, who: dp.who, when: ago(dp.at, s.now), sep: i === 0 ? '0' : '1px solid var(--line-soft)',
    current: i === 0, canRollback: ENGINE === 'mock' && i > 0 && !working && !s.awaiting,
    badgeBg: i === 0 ? 'var(--accent)' : 'var(--surface-2)', badgeFg: i === 0 ? 'var(--on-accent)' : 'var(--muted)',
  }));

  return {
    pv: {
      url,
      liveUrl,
      draftOn,
      hasDraftChanges,
      caption,
      empty: !url,
      host: s.siteHost,
      hasSite: ENGINE === 'mock' || !!s.siteId,
    },
    checks, checksFor, checksColor, deploys, host: s.siteHost,
  };
}

export function diffsView(d: Derived) {
  return d.mine.filter((c) => c.status === 'review' || c.status === 'live').flatMap((c) => (c.diffHunks ?? (c.diffHunk ? [c.diffHunk] : [])).map((hunk, i) => {
    return {
      key: c.id + ':' + i, file: hunk.file, stats: hunk.stats, title: c.title + (c.status === 'live' ? ' · live' : ' · draft'),
      lines: hunk.lines.map(([sign, text]) => ({
        sign: sign === ' ' ? '' : sign, text,
        bg: sign === '+' ? 'rgba(62,207,142,0.09)' : sign === '-' ? 'rgba(229,72,77,0.09)' : 'transparent',
        color: sign === '+' ? '#a7f0c4' : sign === '-' ? '#f4a5a7' : 'var(--muted)',
        signColor: sign === '+' ? 'var(--ok)' : 'var(--danger)',
      })),
    };
  }));
}

export function topBarView(s: WorkspaceState, d: Derived, changesCount: number, logTotal: number) {
  const tab = (k: WorkspaceState['tab']) => ({ bg: s.tab === k ? 'var(--accent-soft)' : 'transparent', fg: s.tab === k ? 'var(--accent-text)' : 'var(--muted)' });
  return {
    tabPreview: tab('preview'), tabChanges: tab('changes'), tabLogs: tab('logs'),
    changesCount, logStreaming: d.busy, logTotal,
    url: d.draftOn ? (s.previewUrl ? hostOf(s.previewUrl) : ENGINE === 'mock' ? SITE.previewHost : s.siteHost) : s.siteHost,
    liveBg: !d.draftOn ? 'var(--surface-2)' : 'transparent', liveFg: !d.draftOn ? 'var(--text)' : 'var(--muted)',
    draftBg: d.draftOn ? 'var(--accent-soft)' : 'transparent', draftFg: d.draftOn ? 'var(--accent-text)' : 'var(--muted)',
  };
}

function hostOf(url: string) {
  try { return new URL(url).host; } catch { return url.replace(/^https?:\/\//, ''); }
}
