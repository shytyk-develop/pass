// Workspace SVG icons.
import { useId, type CSSProperties } from 'react';

type P = { size?: number; className?: string; style?: CSSProperties; stroke?: string; sw?: number };

/** Pass logo, traced from pass-logo.png. The same shape is in src/app/icon.svg. Made for dark backgrounds. */
export const LOGO_VIEW_BOX = '355 332 542 542';
export const LOGO_BACK = 'M613 337Q628 328 643 336L875 464Q882 468 885 473L781 525Q768 532 755 525L643 463Q628 455 613 463L514 517Q498 526 498 545L498 660Q498 677 512 684L524 690L524 819L386 743Q367 732 367 711L367 491Q367 470 386 460Z';
export const LOGO_FRONT = 'M885 498L885 713Q885 735 867 745L650 868Q632 878 614 868L550 834L550 707L617 745Q636 753 636 735L636 640Q636 622 652 614Z';

/** Fills of the two parts: `id`a for the back, `id`b for the front. Goes inside <defs>. */
export function LogoGradients({ id }: { id: string }) {
  return (
    <>
      <linearGradient id={id + 'a'} gradientUnits="userSpaceOnUse" x1="440" y1="430" x2="690" y2="680">
        <stop offset="0.45" stopColor="#f8f8f8" /><stop offset="1" stopColor="#b4b4b4" />
      </linearGradient>
      <linearGradient id={id + 'b'} gradientUnits="userSpaceOnUse" x1="620" y1="620" x2="800" y2="800">
        <stop offset="0.3" stopColor="#f6f6f6" /><stop offset="1" stopColor="#b8b8b8" />
      </linearGradient>
    </>
  );
}

/** Marks the logo that the loading splash turns into. */
export const SPLASH_TARGET = 'data-splash-target';

/** `splashTarget`: the main logo of its screen, one per screen. */
export function Logo({ size = 24, splashTarget = false }: { size?: number; splashTarget?: boolean }) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox={LOGO_VIEW_BOX} aria-hidden="true" {...(splashTarget && { [SPLASH_TARGET]: '' })}>
      <defs><LogoGradients id={id} /></defs>
      <path d={LOGO_BACK} fill={`url(#${id}a)`} />
      <path d={LOGO_FRONT} fill={`url(#${id}b)`} />
    </svg>
  );
}

/** Spinner: soft ring + accent arc. `current` draws the arc in currentColor (status chip). */
export function Spinner({ size = 13, current = false }: { size?: number; current?: boolean }) {
  return (
    <svg className="spin" width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" style={{ stroke: 'var(--accent-soft)' }} strokeWidth="3" />
      {current
        ? <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
        : <path d="M21 12a9 9 0 0 0-9-9" style={{ stroke: 'var(--accent)' }} strokeWidth="3" strokeLinecap="round" />}
    </svg>
  );
}

/** Generic stroked 24×24 icon. */
function Stroke({ d, size = 14, className, style, stroke = 'currentColor', sw = 2, join = true, ariaLabel }: P & { d: string | string[]; join?: boolean; ariaLabel?: string }) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth={sw} strokeLinecap="round"
      strokeLinejoin={join ? 'round' : undefined} className={className} style={style}
      aria-hidden={ariaLabel ? undefined : 'true'} aria-label={ariaLabel}
    >
      {(Array.isArray(d) ? d : [d]).map((p) => <path key={p} d={p} />)}
    </svg>
  );
}

export const Check = (p: P) => <Stroke d="M20 6 9 17l-5-5" {...p} />;
export const UpDown = (p: P) => <Stroke d="m7 15 5 5 5-5M7 9l5-5 5 5" {...p} />;
export const Plus = (p: P) => <Stroke d="M12 5v14M5 12h14" join={false} {...p} />;
export const Search = (p: P) => <Stroke d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.3-4.3" join={false} {...p} />;
export const Pencil = (p: P) => <Stroke d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" {...p} />;
export const Moon = (p: P) => <Stroke d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z" {...p} />;
export const Clock = (p: P) => <Stroke d="M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" {...p} />;
export const Palette = (p: P) => <Stroke d={['M12 21a9 9 0 1 1 9-9c0 2.2-1.8 3.5-4 3.5h-1.8a1.7 1.7 0 0 0-1.2 2.9c.8.9.2 2.6-2 2.6z', 'M7.5 12h.01M10 7.8h.01M15 8.2h.01']} {...p} />;
export const Tag = (p: P) => <Stroke d={['M3 4v7.2a2 2 0 0 0 .6 1.4l7.8 7.8a2 2 0 0 0 2.8 0l6.2-6.2a2 2 0 0 0 0-2.8l-7.8-7.8A2 2 0 0 0 11.2 3H4a1 1 0 0 0-1 1z', 'M7.5 7.5h.01']} {...p} />;
export const Dock = (p: P) => <Stroke d={['M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z', 'M3 15h18']} {...p} />;
export const ArrowRight = (p: P) => <Stroke d="M5 12h14M13 6l6 6-6 6" join={false} {...p} />;
export const Chevron = (p: P) => <Stroke d="m9 6 6 6-6 6" join={false} {...p} />;
export const FileIcon = (p: P) => <Stroke d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6" {...p} />;
export const SearchStep = (p: P) => <Stroke d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.3-4.3" {...p} />;
export const Warn = (p: P) => <Stroke d="M12 3 2 21h20zM12 10v5M12 18h.01" {...p} />;
export const Terminal = (p: P) => <Stroke d="m4 17 6-6-6-6M12 19h8" {...p} />;
export const Lines = (p: P) => <Stroke d="M4 6h16M4 12h10M4 18h13" {...p} />;
export const Revert = (p: P) => <Stroke d={['M3 12a9 9 0 1 0 3-6.7L3 8', 'M3 3v5h5']} {...p} />;
export const ArrowUp = (p: P) => <Stroke d="M12 19V5M5 12l7-7 7 7" {...p} />;
export const ArrowUpRight = (p: P) => <Stroke d="M7 17 17 7M8 7h9v9" join={false} {...p} />;
export const Close = (p: P & { ariaLabel?: string }) => <Stroke d="M18 6 6 18M6 6l12 12" join={false} {...p} />;
export const ArrowLeft = (p: P) => <Stroke d="M19 12H5M11 6l-6 6 6 6" join={false} {...p} />;
export const Trash = (p: P) => <Stroke d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" {...p} />;
export const SignOut = (p: P) => <Stroke d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" {...p} />;

export function GitHubMark({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  );
}

export function Lock() {
  return (
    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#6b6b6b" strokeWidth="2" aria-hidden="true">
      <rect x="4" y="11" width="16" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

/** Small filled check badge (green circle, dark tick). */
export function OkBadge({ size = 16, tick = 9 }: { size?: number; tick?: number }) {
  return (
    <span className="flex-none rounded-full bg-ok grid place-items-center" style={{ width: size, height: size }}>
      <Check size={tick} stroke="#03140a" sw={4} />
    </span>
  );
}

/** Soft check badge (16px, translucent green, green tick). */
export function SoftOk({ className = '' }: { className?: string }) {
  return (
    <span className={'w-[16px] h-[16px] flex-none rounded-full grid place-items-center ' + className} style={{ background: 'rgba(62,207,142,0.16)' }}>
      <Check size={9} sw={4} stroke="none" style={{ stroke: 'var(--ok)' }} />
    </span>
  );
}

/** The coffee cup in the café hero. */
export function Cup() {
  return (
    <svg width="130" height="98" viewBox="0 0 160 120" fill="none" stroke="#3b2a1a" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
      <ellipse cx="80" cy="98" rx="58" ry="10" fill="#fdfbf7" />
      <path d="M44 52h72c0 30-14 42-36 42s-36-12-36-42z" fill="#fdfbf7" />
      <ellipse cx="80" cy="52" rx="36" ry="7" fill="#b98a5e" />
      <path d="M116 60c18 0 18 22-2 22" />
      <path d="M70 40c-6-8 6-12 0-20M90 40c-6-8 6-12 0-20" strokeOpacity="0.35" />
    </svg>
  );
}
