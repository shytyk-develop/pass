import type { ApiRepo, ApiSite } from '@/lib/engine/client';
import { repoIcon, siteIcon } from '@/lib/site';
import type { Logo } from '@/lib/stacks';
import { GitHubMark } from '../icons';
import { SiteIcon } from '../SiteIcon';

/** The site's own icon, or the logo of what it is built with. */
export function RepoIcon({ repo, site, logo, known }: { repo?: ApiRepo; site?: ApiSite; logo?: Logo; known: boolean }) {
  const src = (site && siteIcon(site)) || (repo ? repoIcon(repo) : null);
  const mark = logo
    ? <svg width={20} height={20} viewBox="0 0 24 24" fill={logo.color ?? 'currentColor'} aria-hidden="true"><path d={logo.path} /></svg>
    : <span className="grid text-subtle"><GitHubMark size={18} /></span>;
  return (
    <span className={'w-[36px] h-[36px] flex-none rounded-[8px] border border-line bg-surface-2 text-text grid place-items-center' + (known ? '' : ' pulse')}>
      {known && <span className="appear"><SiteIcon key={src} src={src} instead={mark} size={22} /></span>}
    </span>
  );
}
