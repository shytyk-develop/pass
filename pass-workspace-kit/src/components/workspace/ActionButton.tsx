import type { CSSProperties, MouseEvent, ReactNode } from 'react';
import type { ActionStatus } from '@/lib/action';

// The outline is a shadow: a border would add to the size, and the color could not cover it.
const SIZE = {
  icon: 'w-[30px] h-[30px] rounded-[7px]',
  s: 'h-[32px] px-[12px] rounded-[8px] text-[13px]',
  m: 'h-[36px] px-[14px] rounded-[8px] text-[13px]',
  l: 'h-[40px] px-[16px] rounded-[9px] text-[14px]',
};
const LOOK = {
  primary: 'border-0 bg-accent text-on-accent font-semibold',
  danger: 'border-0 bg-danger-strong text-white font-semibold',
  plain: 'border-0 shadow-[inset_0_0_0_1px_var(--line)] bg-transparent text-text',
  ghost: 'border-0 bg-transparent text-muted',
};

// How each part looks in each state. globals.css (.act) only says how they get there.
/** The label keeps its place when it cannot be seen: it alone gives the button its size. */
const label = (s: ActionStatus): CSSProperties => (s === 'idle' ? { opacity: 1 } : { opacity: 0, transform: 'scale(.94)', filter: 'blur(3px)' });
const glyph = (s: ActionStatus): CSSProperties => (s === 'idle' ? { opacity: 0, transform: 'scale(.5)' } : { opacity: 1 });
const arc = (s: ActionStatus): CSSProperties => ({ strokeDasharray: s === 'done' || s === 'failed' ? '1 1.2' : '.27 1.2' });
/** The gap is longer than the line: otherwise its round end shows as a dot before it is drawn. */
const line = (drawn: boolean): CSSProperties => ({ strokeDasharray: '1 1.2', strokeDashoffset: drawn ? 0 : 1.1 });
/** Green or red over the whole button. It keeps its color while it fades away. */
const fill = (s: ActionStatus): CSSProperties => (
  s === 'done' ? { background: 'var(--ok)' } : s === 'failed' ? { background: 'var(--danger-strong)' } : { opacity: 0 }
);

type Props = {
  status: ActionStatus;
  /** What the button says. Always there, and its name for screen readers. */
  children: ReactNode;
  /** Read out as the work goes on. On screen there is a sign instead, so the reason of a failure has to stand nearby. */
  busy: string; done: string; failed: string;
  size?: keyof typeof SIZE; look?: keyof typeof LOOK; className?: string;
  type?: 'button' | 'submit'; disabled?: boolean;
  onClick?: (e: MouseEvent) => void;
  /** Makes it a link: for work that goes on on another page. */
  href?: string;
  /** For a button that shows only an icon. */
  title?: string;
};

/**
 * A button for work that takes time. Its size never changes. The label gives way to a turning arc; the arc closes into
 * a circle, a tick or a cross is drawn in it, and the whole button fades to green or red.
 */
export function ActionButton({ status, children, busy, done, failed, size = 'm', look = 'primary', className = '', type = 'button', disabled, onClick, href, title }: Props) {
  const waiting = status === 'busy' || status === 'done';
  const props = {
    className: `act relative overflow-hidden flex-none inline-flex items-center justify-center whitespace-nowrap disabled:opacity-50 ${SIZE[size]} ${LOOK[look]} ${className}`,
    'data-status': status, 'data-look': look, 'aria-busy': status === 'busy', title, 'aria-label': title,
    // Not `disabled`: the browser would drop the focus, and it would be lost by the time the work is over.
    'aria-disabled': waiting || undefined,
    onClick: (e: MouseEvent) => { if (waiting) e.preventDefault(); else onClick?.(e); },
  };
  const px = size === 's' || size === 'icon' ? 16 : 18;
  const sign = { width: px, height: px, viewBox: '0 0 20 20', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;
  const inside = (
    <>
      <span className="act-fill absolute inset-0" style={fill(status)} aria-hidden="true" />
      <span className="act-label relative inline-flex items-center justify-center gap-[8px]" style={label(status)}>{children}</span>
      <span className="absolute inset-0 grid place-items-center pointer-events-none" aria-hidden="true">
        <span className="act-glyph grid" style={glyph(status)}>
          {/* The arc has a drawing of its own: the browser can turn a whole one without the page's help. */}
          <svg {...sign} className="act-turn col-start-1 row-start-1"><circle className="act-arc" cx="10" cy="10" r="8" pathLength={1} style={arc(status)} /></svg>
          <svg {...sign} className="col-start-1 row-start-1">
            <circle cx="10" cy="10" r="8" strokeOpacity={0.2} />
            <path className="act-line" d="M6.5 10.4 9 12.8 13.6 7.6" pathLength={1} style={line(status === 'done')} />
            <path className="act-line" d="M7.4 7.4 12.6 12.6" pathLength={1} style={line(status === 'failed')} />
            <path className="act-line" d="M12.6 7.4 7.4 12.6" pathLength={1} style={line(status === 'failed')} />
          </svg>
        </span>
      </span>
    </>
  );
  return (
    <>
      {href
        ? <a {...props} href={href}>{inside}</a>
        : <button {...props} type={type} disabled={disabled}>{inside}</button>}
      <span role="status" className="sr-only">{status === 'busy' ? busy : status === 'done' ? done : status === 'failed' ? failed : ''}</span>
    </>
  );
}

/** Two labels for one button. It is as wide as the longer one, so it stays the same when they change places. */
export function Either({ second, children }: { second: boolean; children: [ReactNode, ReactNode] }) {
  return (
    <span className="inline-grid">
      {children.map((text, i) => {
        const on = (i === 1) === second;
        return <span key={i} className="act-either col-start-1 row-start-1 text-center" aria-hidden={!on} style={on ? { opacity: 1 } : { opacity: 0, transform: `translateY(${i ? 8 : -8}px)` }}>{text}</span>;
      })}
    </span>
  );
}
