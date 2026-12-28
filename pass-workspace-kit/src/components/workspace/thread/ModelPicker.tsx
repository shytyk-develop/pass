import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import { effortsOf, fullName, keyWord, missing, modelOf, providerOf, siteKey, type Choice, type Effort } from '@/lib/models';
import { api, ui, useWorkspace } from '@/lib/store';
import { AgentMark, Check, Chevron } from '../icons';
import { EffortTrack } from './EffortTrack';

const CHIP = 'mono h-[24px] rounded-[6px] text-[11px] leading-[24px] whitespace-nowrap ';
const NAME = 'ease h-full px-[8px] rounded-[6px] border-0 ';

/** Closes on a press somewhere else. */
function useDismiss(root: RefObject<HTMLElement | null>, open: boolean, setOpen: (open: boolean) => void) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const onBlur = () => setOpen(false); // a click inside the site preview: its iframe keeps the click to itself
    document.addEventListener('pointerdown', onDown);
    window.addEventListener('blur', onBlur);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      window.removeEventListener('blur', onBlur);
    };
  }, [root, open, setOpen]);
}

/** Who does the next change. The providers and their models open above it. */
function ModelButton({ choice, disabled, open, setOpen }: { choice: Choice; disabled: boolean; open: boolean; setOpen: (open: boolean) => void }) {
  const list = useWorkspace((s) => s.catalogue);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const [there, setThere] = useState(open); // it goes the way it came, and only then it is gone
  if (open && !there) setThere(true);
  useDismiss(root, open, setOpen);

  function onKey(e: KeyboardEvent) {
    if (!open || e.metaKey || e.ctrlKey || e.altKey) return;
    e.stopPropagation(); // on the rest of the screen Escape, N and 1–3 mean something else
    if (e.key !== 'Escape') return;
    e.preventDefault();
    setOpen(false);
    button.current?.focus();
  }

  const name = modelOf(list, choice)?.name ?? choice.model;
  const works = useWorkspace((s) => !missing(s.agent, choice.provider));
  return (
    <div ref={root} onKeyDown={onKey} onBlur={(e) => { if (e.relatedTarget && !root.current?.contains(e.relatedTarget)) setOpen(false); }} className="relative flex-none">
      <button
        ref={button} type="button" disabled={disabled} onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog"
        aria-label={'Model: ' + fullName(list, choice.provider, choice.model)} title={modelOf(list, choice)?.hint}
        className={CHIP + NAME + 'flex items-center gap-[6px] ' + (open ? 'bg-line ' : 'bg-surface-2 ') + (disabled ? 'text-muted' : 'text-text hover:bg-line')}
      >
        <AgentMark provider={choice.provider} size={12} on={works && !disabled} />{name}
        <Chevron size={10} sw={2.2} className="flex-none text-muted" style={{ transform: 'rotate(-90deg)' }} />
      </button>
      {there && <ModelMenu choice={choice} open={open} gone={() => setThere(false)} done={() => { setOpen(false); button.current?.focus(); }} />}
    </div>
  );
}

const ROW = 32;
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The providers are tabs, and below are the models of one of them. It is equally high for all, so nothing jumps. */
function ModelMenu({ choice, open, gone, done }: { choice: Choice; open: boolean; /** It has left. */ gone: () => void; done: () => void }) {
  const list = useWorkspace((s) => s.catalogue);
  const agent = useWorkspace((s) => s.agent);
  const [shown, setShown] = useState(choice.provider);
  const [over, setOver] = useState<string | null>(null);
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => { (menu.current?.querySelector<HTMLElement>('[aria-checked=true]') ?? menu.current?.querySelector<HTMLElement>('[aria-selected=true]'))?.focus(); }, []);

  const provider = providerOf(list, shown);
  if (!list || !provider) return null;
  const at = list.providers.indexOf(provider);
  const mine = siteKey(agent, shown);
  const key = provider.keys.find((k) => k.auth === mine?.auth) ?? provider.keys[0];
  const word = keyWord(key.auth);
  const locked = missing(agent, shown) !== null;
  const mark = choice.provider === shown ? choice.model : null;
  // “complex work, paid keys only”: the first part stands in the row, the rest below while the row is pointed at.
  const [, ...rest] = provider.models.find((m) => m.id === (over ?? mark))?.hint.split(', ') ?? [];
  const note = !locked && rest.length ? capital(rest.join(', ')) : key.billing.split('. ')[0];

  function onKey(e: KeyboardEvent) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const side = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    const way = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!side && !way) return;
    e.preventDefault();
    const tabs = [...(menu.current?.querySelectorAll<HTMLElement>('[role=tab]') ?? [])];
    if (side) {
      const to = (at + side + tabs.length) % tabs.length;
      show(list!.providers[to].id);
      tabs[to].focus();
      return;
    }
    const all = [tabs[at], ...(menu.current?.querySelectorAll<HTMLElement>('[role=tabpanel] button') ?? [])];
    all[(all.indexOf(document.activeElement as HTMLElement) + way! + all.length) % all.length]?.focus();
  }
  const show = (id: string) => { setShown(id); setOver(null); };

  return (
    <div ref={menu} data-gone={!open} inert={!open} onAnimationEnd={(e) => { if (!open && e.target === e.currentTarget) gone(); }} role="dialog" aria-label="Choose a model" onKeyDown={onKey} className="menu absolute left-[-6px] bottom-[calc(100%+10px)] z-30 w-[272px] rounded-[12px] border border-line bg-surface p-[5px] font-sans">
      <div role="tablist" aria-label="Providers" className="relative flex rounded-[8px] bg-bg">
        <span aria-hidden="true" className="absolute inset-y-0 left-0 rounded-[8px] bg-surface-2 transition-transform duration-200 ease-out motion-reduce:transition-none" style={{ width: 100 / list.providers.length + '%', transform: `translateX(${at * 100}%)` }} />
        {list.providers.map((p) => {
          const on = p.id === shown;
          return (
            <button
              key={p.id} type="button" role="tab" id={'models-of-' + p.id} aria-selected={on} aria-controls="models" tabIndex={on ? 0 : -1} onClick={() => show(p.id)}
              className={'ease relative flex-1 min-w-0 h-[30px] rounded-[8px] border-0 bg-transparent flex items-center justify-center gap-[6px] text-[12px] ' + (on ? 'text-text' : 'text-muted hover:text-text')}
            >
              <AgentMark provider={p.id} size={13} on={missing(agent, p.id) === null} />{p.name}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" id="models" aria-labelledby={'models-of-' + shown} className="mt-[5px]" style={{ minHeight: Math.max(...list.providers.map((p) => p.models.length)) * ROW }}>
        {locked ? (
          <div className="flex flex-col items-center justify-center gap-[10px] text-[12px] leading-[16px] text-muted" style={{ height: provider.models.length * ROW }}>
            <p>{mine?.problem ? `The ${word} didn’t work on the last run` : `No ${provider.name} ${word} on this site yet`}</p>
            <button type="button" onClick={() => { done(); ui.addKey(provider.id); }} className="ease h-[28px] px-[12px] rounded-[7px] border border-line bg-surface-2 text-text text-[12px] hover:bg-line">{mine?.problem ? `Replace ${word}` : `Add ${word}`}</button>
          </div>
        ) : (
          <div role="radiogroup" aria-label={provider.name + ' models'} onPointerLeave={() => setOver(null)}>
            {provider.models.map((m) => (
              <button
                key={m.id} type="button" role="radio" aria-checked={m.id === mark} title={m.hint} onClick={() => { api?.pickModel(provider.id, m.id); done(); }}
                onPointerEnter={() => setOver(m.id)} onFocus={() => setOver(m.id)}
                className="nav-row w-full px-[8px] rounded-[7px] border-0 bg-transparent flex items-center gap-[8px] text-left text-[13px] text-text" style={{ height: ROW }}
              >
                <span className="flex-none w-[12px]">{m.id === mark && <Check size={12} sw={2.4} />}</span>
                <span className="flex-none">{m.name}</span>
                <span className="flex-1 min-w-0 truncate text-right text-[12px] text-subtle">{m.hint.split(', ')[0]}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <p title={key.billing} className="mt-[5px] pt-[7px] pb-[3px] px-[8px] border-t border-line-soft truncate text-[11px] leading-[16px] text-muted">{note}</p>
    </div>
  );
}

type Word = { n: number; level: Effort; /** 1: to a harder one, the drum turns up. */ way: number };

/** The name of the level on a drum that turns to the next one. The harder the model thinks, the hotter the name. */
function Level({ level, off }: { level: Effort; off: boolean }) {
  const order = useWorkspace((s) => s.catalogue?.efforts);
  const [now, setNow] = useState<Word>({ n: 0, level, way: 0 });
  const [old, setOld] = useState<Word | null>(null);
  if (now.level.id !== level.id) {
    const at = (x: Effort) => order?.findIndex((e) => e.id === x.id) ?? 0;
    const way = at(level) > at(now.level) ? 1 : -1;
    setOld({ ...now, way });
    setNow({ n: now.n + 1, level, way });
  }
  const word = (w: Word, leaves: boolean) => (
    <span
      key={w.n} className="level" data-level={off ? undefined : w.level.id} data-turn={leaves ? 'out' : w.way ? 'in' : undefined}
      style={{ '--way': w.way } as CSSProperties} onAnimationEnd={leaves ? () => setOld(null) : undefined}
    >
      {w.level.name}
    </span>
  );
  return <span className="drum" aria-hidden="true"><span className="invisible">Medium</span>{old && word(old, true)}{word(now, false)}</span>;
}

/** How hard it thinks, in the levels that the model has. The slider comes out of the chip to the right. */
function EffortSlider({ levels, usual, effort, disabled, open, setOpen }: { levels: Effort[]; usual: string; effort: string; disabled: boolean; open: boolean; setOpen: (open: boolean) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const range = useRef<HTMLDivElement>(null);
  const at = Math.max(0, levels.findIndex((e) => e.id === effort));
  useDismiss(root, open, setOpen);
  useEffect(() => { if (open) range.current?.focus({ preventScroll: true }); }, [open]);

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
        aria-label={'Effort: ' + levels[at].name} title={`${levels[at].name}: ${levels[at].hint}`}
        className={NAME + 'bg-transparent ' + (disabled || open ? '' : 'hover:bg-line')}
      >
        <Level level={levels[at]} off={disabled} />
      </button>
      <div className="effort" inert={!open}><EffortTrack ref={range} levels={levels} usual={usual} at={at} open={open} pick={(i) => api?.pickEffort(levels[i].id)} /></div>
    </div>
  );
}

/** The model for the next message. `children` is what stands next to it: it makes room for the slider. */
export function ModelPicker({ choice, disabled, children }: { choice: Choice; disabled: boolean; children: ReactNode }) {
  const list = useWorkspace((s) => s.catalogue);
  const [open, setOpen] = useState<'model' | 'effort' | null>(null);
  if (disabled && open) setOpen(null);
  const model = modelOf(list, choice);
  const levels = effortsOf(list, model);
  const away = open === 'effort';
  return (
    <>
      <ModelButton choice={choice} disabled={disabled} open={open === 'model'} setOpen={(on) => setOpen(on ? 'model' : null)} />
      {model && levels.length > 0 && (
        <EffortSlider key={levels.length} levels={levels} usual={model.effort} effort={choice.effort} disabled={disabled} open={away} setOpen={(on) => setOpen(on ? 'effort' : null)} />
      )}
      <span className="picker-rest flex-1 min-w-0 overflow-hidden flex items-center gap-[8px]" data-away={away} inert={away}>{children}</span>
    </>
  );
}
