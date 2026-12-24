import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react';
import { EFFORTS, MODELS, modelName, type ClaudeEffort, type ClaudeModel } from '@/lib/models';
import { api } from '@/lib/store';
import { EffortTrack } from './EffortTrack';

const CHIP = 'mono h-[24px] rounded-[6px] text-[11px] leading-[24px] whitespace-nowrap ';
const NAME = 'ease h-full px-[8px] rounded-[6px] border-0 ';

/** All the names lie in one place and one of them is seen, so the chip is always as wide as the longest. */
const Fade = ({ names, at }: { names: string[]; at: number }) => (
  <span className="grid" aria-hidden="true">{names.map((name, i) => <span key={name} data-on={i === at} className="pick-name">{name}</span>)}</span>
);

/** Which Claude does the next change. A click takes the next one. */
function ModelButton({ model, disabled }: { model: ClaudeModel; disabled: boolean }) {
  const at = MODELS.findIndex((m) => m.id === model);
  return (
    <button
      type="button" disabled={disabled} onClick={() => api?.pickModel(MODELS[(at + 1) % MODELS.length].id)}
      aria-label={'Claude model: ' + modelName(model)} title={`${MODELS[at].name}: ${MODELS[at].hint}. Click for ${MODELS[(at + 1) % MODELS.length].name}`}
      className={CHIP + NAME + 'flex-none bg-surface-2 ' + (disabled ? 'text-muted' : 'text-text hover:bg-line')}
    >
      <Fade names={MODELS.map((m) => m.name)} at={at} />
    </button>
  );
}

type Word = { n: number; at: number; /** 1: to a harder one, the drum turns up. */ way: number };

/** The name of the level on a drum that turns to the next one. The harder Claude thinks, the hotter the name. */
function Level({ at, off }: { at: number; off: boolean }) {
  const [now, setNow] = useState<Word>({ n: 0, at, way: 0 });
  const [old, setOld] = useState<Word | null>(null);
  if (now.at !== at) {
    const way = at > now.at ? 1 : -1;
    setOld({ ...now, way });
    setNow({ n: now.n + 1, at, way });
  }
  const word = (w: Word, leaves: boolean) => (
    <span
      key={w.n} className="level" data-level={off ? undefined : EFFORTS[w.at].id} data-turn={leaves ? 'out' : w.way ? 'in' : undefined}
      style={{ '--way': w.way } as CSSProperties} onAnimationEnd={leaves ? () => setOld(null) : undefined}
    >
      {EFFORTS[w.at].name}
    </span>
  );
  return <span className="drum" aria-hidden="true"><span className="invisible">Medium</span>{old && word(old, true)}{word(now, false)}</span>;
}

/** How hard it thinks. The slider comes out of the chip to the right. */
function EffortSlider({ effort, disabled, open, setOpen }: { effort: ClaudeEffort; disabled: boolean; open: boolean; setOpen: (open: boolean) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const range = useRef<HTMLDivElement>(null);
  const at = EFFORTS.findIndex((e) => e.id === effort);

  useEffect(() => {
    if (!open) return;
    range.current?.focus({ preventScroll: true });
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const onBlur = () => setOpen(false); // a click inside the site preview: its iframe keeps the click to itself
    document.addEventListener('pointerdown', onDown);
    window.addEventListener('blur', onBlur);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      window.removeEventListener('blur', onBlur);
    };
  }, [open, setOpen]);

  function onKey(e: KeyboardEvent) {
    if (!open || e.metaKey || e.ctrlKey || e.altKey) return;
    e.stopPropagation(); // on the rest of the screen Escape, N and 1–3 mean something else
    if (e.key !== 'Escape' && !(e.key === 'Enter' && e.target === range.current)) return;
    e.preventDefault();
    setOpen(false);
    button.current?.focus();
  }

  return (
    <div
      ref={root} data-open={open} onKeyDown={onKey}
      onBlur={(e) => { if (e.relatedTarget && !root.current?.contains(e.relatedTarget)) setOpen(false); }}
      className={CHIP + 'flex-none flex bg-surface-2 ' + (disabled ? 'text-muted' : 'text-text')}
    >
      <button
        ref={button} type="button" disabled={disabled} onClick={() => setOpen(!open)} aria-expanded={open}
        aria-label={'Effort: ' + EFFORTS[at].name} title={`${EFFORTS[at].name}: ${EFFORTS[at].hint}`}
        className={NAME + 'bg-transparent ' + (disabled || open ? '' : 'hover:bg-line')}
      >
        <Level at={at} off={disabled} />
      </button>
      <div className="effort" inert={!open}><EffortTrack ref={range} at={at} open={open} pick={(i) => api?.pickEffort(EFFORTS[i].id)} /></div>
    </div>
  );
}

/** The Claude for the next message. `children` is what stands next to it: it makes room for the slider. */
export function ClaudePicker({ model, effort, disabled, children }: { model: ClaudeModel; effort: ClaudeEffort; disabled: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  if (disabled && open) setOpen(false);
  return (
    <>
      <ModelButton model={model} disabled={disabled} />
      <EffortSlider effort={effort} disabled={disabled} open={open} setOpen={setOpen} />
      <span className="picker-rest flex-1 min-w-0 overflow-hidden flex items-center gap-[8px]" data-away={open} inert={open}>{children}</span>
    </>
  );
}
