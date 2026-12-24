import type { ApiRepo, ApiSite, ApiSummary } from './engine/client';
import type { Target } from './engine/types';

function hostOf(url: string | null) {
  try { return url ? new URL(url).host.replace(/^www\./, '') : ''; } catch { return ''; }
}

/** How a connected site is called on screen. Without an address it goes by its repository. */
export function siteLabel(site: ApiSite) {
  const host = hostOf(site.production_url);
  return {
    /** demopass.vercel.app → demopass; a custom domain is shown as is. */
    name: host.replace(/\.vercel\.app$/, '') || site.repo.split('/')[1],
    host: host || site.repo,
  };
}

/** Where the site's own icon is. Pass's server gets it from the site. A new address means a new icon. */
export function siteIcon(site: ApiSite) {
  return site.production_url && `/api/sites/${encodeURIComponent(site.id)}/icon?of=${encodeURIComponent(site.production_url)}`;
}

/** The icon that a repository brings along for its site. */
export function repoIcon(repo: ApiRepo) {
  return repo.icon && `/api/github/repos/${repo.full_name}/icon/${repo.icon}`;
}

/** The version that Pass calls “v3” or “before Pass”. Null when there is none. */
export function targetNamed(requests: ApiSummary[], name: string): Target | null {
  if (name === 'before Pass') return { v: 0, id: null };
  const r = requests.find((x) => x.version !== null && 'v' + x.version === name);
  return r ? { v: r.version as number, id: r.id } : null;
}

/** Version numbers of the requests that went live. */
export function versionsOf(requests: ApiSummary[]): Map<string, number> {
  return new Map(requests.flatMap((r) => (r.version === null ? [] : [[r.id, r.version] as const])));
}
