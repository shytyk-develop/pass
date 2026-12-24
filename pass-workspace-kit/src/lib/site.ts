import type { ApiRepo, ApiSite, ApiSummary } from './engine/client';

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

/** Version numbers of the shipped requests: the first one that went live is v1. */
export function versionsOf(requests: ApiSummary[]): Map<string, number> {
  const live = requests.filter((r) => r.status === 'live').sort((a, b) => a.updated_at.localeCompare(b.updated_at));
  return new Map(live.map((r, i) => [r.id, i + 1]));
}
