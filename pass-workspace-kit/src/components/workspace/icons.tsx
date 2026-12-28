// Workspace SVG icons.
import { useId, type CSSProperties } from 'react';
import { LOGO_BACK, LOGO_FRONT, LOGO_VIEW_BOX } from '@/lib/logo-shape';
import { inPhase } from '@/lib/phase';

type P = { size?: number; className?: string; style?: CSSProperties; stroke?: string; sw?: number };

export { LOGO_BACK, LOGO_FRONT, LOGO_VIEW_BOX };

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
    <svg ref={inPhase} className="spin" width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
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
/** A file with something added and something taken away. */
export const FileDiff = (p: P) => <Stroke d={['M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z', 'M9 10h6M12 13V7M9 17h6']} {...p} />;
/** A shipping container: one version of the site, packed and delivered. */
export const Container = (p: P) => (
  <Stroke
    d={['M22 7.7c0-.6-.4-1.2-.8-1.5l-6.3-3.9a1.72 1.72 0 0 0-1.7 0l-10.3 6c-.5.2-.9.8-.9 1.4v6.6c0 .5.4 1.2.8 1.5l6.3 3.9a1.72 1.72 0 0 0 1.7 0l10.3-6c.5-.3.9-1 .9-1.5Z', 'M10 21.9V14L2.1 9.1', 'm10 14 11.9-6.9', 'M14 19.8v-8.1', 'M18 17.5V9.4']}
    {...p}
  />
);
export const Plus = (p: P) => <Stroke d="M12 5v14M5 12h14" join={false} {...p} />;
export const Search = (p: P) => <Stroke d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.3-4.3" join={false} {...p} />;
export const Pencil = (p: P) => <Stroke d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" {...p} />;
export const Moon = (p: P) => <Stroke d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z" {...p} />;
export const Person = (p: P) => <Stroke d={['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M4.5 20.5a7.5 7.5 0 0 1 15 0']} {...p} />;
export const People = (p: P) => <Stroke d={['M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z', 'M2.5 20a6.5 6.5 0 0 1 13 0M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.2a6.5 6.5 0 0 1 3.5 5.8']} {...p} />;
export const Pin = (p: P) => <Stroke d={['M12 21.5s7-6.2 7-11.5a7 7 0 1 0-14 0c0 5.3 7 11.5 7 11.5z', 'M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z']} {...p} />;
export const Coin = (p: P) => <Stroke d={['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M14.8 9.2c-.5-.9-1.5-1.4-2.8-1.4-1.7 0-2.8.8-2.8 2s1 1.8 2.8 2.2 2.9.9 2.9 2.2-1.2 2-2.9 2c-1.4 0-2.5-.5-3-1.5M12 6.3v1.5M12 16.2v1.5']} {...p} />;
export const Clock = (p: P) => <Stroke d="M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" {...p} />;
export const Palette = (p: P) => <Stroke d={['M12 21a9 9 0 1 1 9-9c0 2.2-1.8 3.5-4 3.5h-1.8a1.7 1.7 0 0 0-1.2 2.9c.8.9.2 2.6-2 2.6z', 'M7.5 12h.01M10 7.8h.01M15 8.2h.01']} {...p} />;
export const Tag = (p: P) => <Stroke d={['M3 4v7.2a2 2 0 0 0 .6 1.4l7.8 7.8a2 2 0 0 0 2.8 0l6.2-6.2a2 2 0 0 0 0-2.8l-7.8-7.8A2 2 0 0 0 11.2 3H4a1 1 0 0 0-1 1z', 'M7.5 7.5h.01']} {...p} />;
export const Dock = (p: P) => <Stroke d={['M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z', 'M3 15h18']} {...p} />;
export const ArrowRight = (p: P) => <Stroke d="M5 12h14M13 6l6 6-6 6" join={false} {...p} />;
export const Chevron = (p: P) => <Stroke d="m9 6 6 6-6 6" join={false} {...p} />;
export const FileIcon = (p: P) => <Stroke d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6" {...p} />;
export const SearchStep = (p: P) => <Stroke d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.3-4.3" {...p} />;
export const Warn = (p: P) => <Stroke d="M12 3 2 21h20zM12 10v5M12 18h.01" {...p} />;
/** Something to look at. */
export const Bang = (p: P) => <Stroke d={['M12 4v10', 'M12 19.5h.01']} sw={2.6} {...p} />;
export const Terminal = (p: P) => <Stroke d="m4 17 6-6-6-6M12 19h8" {...p} />;
/** The whole internet, and with it those who read a site for their answers. */
export const Globe = (p: P) => <Stroke d={['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M3 12h18', 'M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9s1.3-6.4 3.8-9z']} {...p} />;
export const Lines = (p: P) => <Stroke d="M4 6h16M4 12h10M4 18h13" {...p} />;
export const Revert = (p: P) => <Stroke d={['M3 12a9 9 0 1 0 3-6.7L3 8', 'M3 3v5h5']} {...p} />;
export const ArrowUp = (p: P) => <Stroke d="M12 19V5M5 12l7-7 7 7" {...p} />;
export const ArrowUpRight = (p: P) => <Stroke d="M7 17 17 7M8 7h9v9" join={false} {...p} />;
export const Monitor = (p: P) => <Stroke d={['M4 4h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z', 'M8 21h8M12 17v4']} {...p} />;
export const Tablet = (p: P) => <Stroke d={['M6 2h12a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z', 'M12 18h.01']} {...p} />;
export const Phone = (p: P) => <Stroke d={['M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z', 'M12 18h.01']} {...p} />;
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

/** Claude's own color. */
const CLAY = '#d97757';
/** The logos of those who can do the work or are asked, each in its color. */
const MARKS: Record<string, [color: string, path: string]> = {
  claude: [CLAY, 'm4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z'],
  openai: ['#ededed', 'M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z'],
  gemini: ['#6c9cf5', 'M11.04 19.32Q12 21.51 12 24q0-2.49.93-4.68.96-2.19 2.58-3.81t3.81-2.55Q21.51 12 24 12q-2.49 0-4.68-.93a12.3 12.3 0 0 1-3.81-2.58 12.3 12.3 0 0 1-2.58-3.81Q12 2.49 12 0q0 2.49-.96 4.68-.93 2.19-2.55 3.81a12.3 12.3 0 0 1-3.81 2.58Q2.49 12 0 12q2.49 0 4.68.96 2.19.93 3.81 2.55t2.55 3.81'],
};
MARKS.google = ['#e8eaed', 'M12.48 10.92v3.28h7.84c-.24 1.84-.853 3.187-1.787 4.133-1.147 1.147-2.933 2.4-6.053 2.4-4.827 0-8.6-3.893-8.6-8.72s3.773-8.72 8.6-8.72c2.6 0 4.507 1.027 5.907 2.347l2.307-2.307C18.747 1.44 16.133 0 12.48 0 5.867 0 .307 5.387.307 12s5.56 12 12.173 12c3.573 0 6.267-1.173 8.373-3.36 2.16-2.16 2.84-5.213 2.84-7.667 0-.76-.053-1.467-.173-2.053H12.48z'];
export const markColor = (provider: string) => MARKS[provider]?.[0] ?? '#d4d4d4';
/** The logo of a provider. Gray while it has no key. */
export function AgentMark({ provider, size = 28, on = true }: { provider: string; size?: number; on?: boolean }) {
  const mark = MARKS[provider];
  if (!mark) return <Terminal size={size} className="flex-none" />;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className="block flex-none" style={{ fill: on ? mark[0] : '#5f5f5f', transition: 'fill .5s ease' }} aria-hidden="true">
      <path d={mark[1]} />
    </svg>
  );
}
