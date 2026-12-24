import { ArrowUpRight } from '../icons';

/** Claude's run in the repository's GitHub Actions. */
export const RunLink = ({ href }: { href: string }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="self-start text-[13px] text-text underline underline-offset-[3px] inline-flex items-center gap-[4px]">
    View the run on GitHub<ArrowUpRight size={12} />
  </a>
);
