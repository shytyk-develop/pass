import { ENGINE, SITE } from '../config';
import type { DiffHunk, WorkspaceState } from '../engine/types';
import { ago } from '../format';
import type { Derived } from './derive';
import { editsOf, fileOf, type Edit, type FileKind } from './edits';
import { pathView } from './path';

export function previewView(s: WorkspaceState, d: Derived) {
  const { draftOn, busy, hasDraftChanges } = d;
  const liveUrl = s.prodUrl;
  const draftUrl = s.previewUrl;
  const url = draftOn ? (draftUrl || liveUrl) : liveUrl;
  const hasSite = ENGINE === 'mock' || !!s.siteId;

  const deploys = s.deployments.map((dp, i) => ({
    v: dp.v, id: dp.id, label: 'v' + dp.v, title: dp.title, who: dp.who, when: ago(dp.at, s.now),
    canRollback: ENGINE === 'mock' && i > 0 && !busy && !s.awaiting,
  }));

  // One page for the live site and one for the draft of each site, see SitePreview. A page with another key is loaded anew.
  const page = (siteId: string, kind: 'live' | 'draft', at: string, nth: number) => ({ slot: siteId + ':' + kind, key: [siteId, kind, nth, at].join(), url: at });
  const live = (siteId: string, at: string) => page(siteId, 'live', at, s.reloads[siteId] ?? 0);
  const onDraft = draftOn && !!draftUrl;
  const next = s.warm && s.warm !== s.siteId ? s.sites.find((x) => x.id === s.warm) : undefined;

  return {
    pv: {
      page: !url || !s.siteId ? null : onDraft ? page(s.siteId, 'draft', url, s.messages.filter((m) => m.kind === 'result').length) : live(s.siteId, url),
      /** The site that may be opened next. */
      next: next?.production_url ? { site: next.id, ...live(next.id, next.production_url) } : null,
      draftOn,
      hasDraftChanges,
      host: s.siteHost,
      hasSite,
    },
    deploys,
  };
}

const count = (stats: string, sign: RegExp) => Number(sign.exec(stats)?.[1] ?? 0);

/** Where a picture can be seen: in the draft while there is one. */
function pictureUrl(path: string, base: string | null): string | undefined {
  if (/^https?:/.test(path)) return path;
  const open = path.replace(/^(\.\/)?(public|static)\//, '/');
  if (!base || (open === path && /^(src|app|components|assets)\//.test(path))) return undefined;
  try { return new URL(open.replace(/^\/*/, '/'), base).href; } catch { return undefined; }
}

/** What people see comes before what only the site needs. */
const RANK: FileKind[] = ['page', 'part', 'styles', 'image', 'text'];

/** The changed files of the request, each with what the change means for the site. */
export function changesView(s: WorkspaceState, d: Derived) {
  const files = new Map<string, DiffHunk[]>();
  for (const c of d.mine) {
    if (c.status !== 'review' && c.status !== 'live') continue;
    for (const h of c.diffHunks ?? (c.diffHunk ? [c.diffHunk] : [])) files.set(h.file, [...(files.get(h.file) ?? []), h]);
  }
  const base = (d.reviewing && s.previewUrl) || s.prodUrl;
  const list = [...files].map(([path, hunks]) => {
    const read = hunks.map(editsOf);
    return {
      path, ...fileOf(path), is: hunks[0].is,
      added: hunks.reduce((n, h) => n + count(h.stats, /\+(\d+)/), 0), removed: hunks.reduce((n, h) => n + count(h.stats, /[−-](\d+)/), 0),
      edits: read.flatMap((x) => x.edits).map((e): Edit & { src?: string } => (e.kind === 'image' && !e.gone ? { ...e, src: pictureUrl(e.path, base) } : e)),
      also: [...new Set(read.flatMap((x) => x.also))],
      lines: hunks.flatMap((h, i): DiffHunk['lines'] => (i && h.lines[0]?.[0] !== '@' ? [['@', ''], ...h.lines] : h.lines)),
    };
  });
  return list.sort((a, b) => RANK.indexOf(a.kind) - RANK.indexOf(b.kind));
}

/** What the Preview window says and shows. `url` is null in the demo: its site is drawn here. */
export function screenView(s: WorkspaceState, d: Derived) {
  const path = pathView(s, d);
  const step = path?.preview;
  const draft = d.draftOn && d.hasDraftChanges;
  const url = (d.draftOn && s.previewUrl) || s.prodUrl;
  const title = step?.state === 'run' ? (step.value === 'Starting' ? 'Waiting for the hosting' : 'Building the draft')
    : step?.value === 'Failed' ? 'The draft was not built' : step?.value === 'Stopped' ? 'The draft was stopped'
      : step?.value === 'No preview' ? 'The hosting built no draft' : draft ? 'The draft' : 'The live site';
  return {
    title, run: step?.state === 'run', failed: step?.state === 'stop', reason: path?.reason, link: path?.run, url, draft,
    /** There is something to look at. */ seen: ENGINE === 'mock' || !!url,
    checks: ENGINE === 'mock' && draft ? s.checks.filter((c) => c.status !== 'idle') : [],
  };
}

export function topBarView(s: WorkspaceState, d: Derived) {
  return {
    note: ENGINE === 'api' && !s.siteId ? '' : !d.draftOn ? 'What visitors see' : d.hasDraftChanges ? 'Visitors don’t see it yet' : 'Same as the live site',
    /** What is on screen, for a tab of its own. The demo's site has no address. */
    href: (d.draftOn && s.previewUrl) || s.prodUrl, draftOn: d.draftOn && !!s.previewUrl, draft: d.draftOn,
    url: d.draftOn ? (s.previewUrl ? hostOf(s.previewUrl) : ENGINE === 'mock' ? SITE.previewHost : s.siteHost) : s.siteHost,
    liveBg: !d.draftOn ? 'var(--surface-2)' : 'transparent', liveFg: !d.draftOn ? 'var(--text)' : 'var(--muted)',
    draftBg: d.draftOn ? 'var(--accent-soft)' : 'transparent', draftFg: d.draftOn ? 'var(--accent-text)' : 'var(--muted)',
  };
}

function hostOf(url: string) {
  try { return new URL(url).host; } catch { return url.replace(/^https?:\/\//, ''); }
}
