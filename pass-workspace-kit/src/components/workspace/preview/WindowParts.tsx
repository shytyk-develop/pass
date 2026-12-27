'use client';
import type { ReactNode } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { ArrowUpRight } from '../icons';

const SWEEP = { type: 'spring', stiffness: 400, damping: 35, mass: 0.5 } as const;
/** So many rows come in one after another; the rest is simply there. */
export const REVEALED = 10;

/** A row of a window: it follows the window up, `i` rows after the first one. */
export function Reveal({ i, className, children }: { i: number; className?: string; children: ReactNode }) {
  const still = useReducedMotion();
  const comes = !still && i >= 0 && i < REVEALED;
  return (
    <motion.div
      className={className} initial={comes ? { opacity: 0, y: 14 } : false} animate={{ opacity: 1, y: 0 }}
      transition={{ ...SWEEP, delay: 0.1 + i * 0.03 }}
    >
      {children}
    </motion.div>
  );
}

/** A window that scrolls. The first line leaves room for the cross. */
export function Scroll({ children }: { children: ReactNode }) {
  return (
    <div className="h-full overflow-y-auto overflow-x-hidden overscroll-contain">
      <div className="@container max-w-[880px] min-h-full mx-auto p-[16px] @min-[540px]/dock:p-[24px] flex flex-col">{children}</div>
    </div>
  );
}

/** The one line that says how things stand. */
export const Title = ({ children }: { children: ReactNode }) => <h2 className="text-[20px] leading-[28px] font-medium [overflow-wrap:anywhere]">{children}</h2>;

/** A link that leads out of Pass. `whole`: a long one goes on in the next line instead of being cut. */
export const Out = ({ href, whole = false, children }: { href: string; whole?: boolean; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="max-w-full text-text underline decoration-[#5a5a5a] underline-offset-[4px] hover:decoration-text inline-flex items-center gap-[4px] align-bottom">
    <span className={'min-w-0 ' + (whole ? '[overflow-wrap:anywhere]' : 'truncate')}>{children}</span><ArrowUpRight size={12} className="flex-none" />
  </a>
);

export const QUIET = 'ease h-[32px] px-[12px] rounded-[8px] border border-line bg-transparent text-text text-[13px] inline-flex items-center gap-[8px] whitespace-nowrap hover:bg-surface-2';
