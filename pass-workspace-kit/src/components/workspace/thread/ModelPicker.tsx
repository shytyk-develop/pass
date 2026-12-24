import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import { effortsOf, fullName, keyWord, missing, modelOf, siteKey, type Choice, type Effort, type Model, type Provider } from '@/lib/models';
import { api, ui, useWorkspace } from '@/lib/store';
import { AgentMark, Check, Chevron } from '../icons';
import { Code, secretsOf } from '../preview/ProviderKeys';
import { Out } from '../preview/WindowParts';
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

/** Who does the next change. The list of all providers opens above it. */
function ModelButton({ choice, disabled, open, setOpen }: { choice: Choice; disabled: boolean; open: boolean; setOpen: (open: boolean) => void }) {
  const list = useWorkspace((s) => s.catalogue);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  useDismiss(root, open, setOpen);
  useEffect(() => {
    if (open) (menu.current?.querySelector<HTMLElement>('[aria-checked=true]') ?? menu.current?.querySelector<HTMLElement>('button'))?.focus();
  }, [open]);

  function onKey(e: KeyboardEvent) {
    if (!open || e.metaKey || e.ctrlKey || e.altKey) return;
    e.stopPropagation(); // on the rest of the screen Escape, N and 1–3 mean something else
    if (e.key === 'Escape') { e.preventDefault(); setOpen(false); button.current?.focus(); return; }
    const way = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!way) return;
    e.preventDefault();
    const all = [...(menu.current?.querySelectorAll<HTMLElement>('button, a') ?? [])];
    all[(all.indexOf(document.activeElement as HTMLElement) + way + all.length) % all.length]?.focus();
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
      {open && (
        <div ref={menu} role="dialog" aria-label="Choose a model" className="menu absolute left-[-6px] bottom-[calc(100%+10px)] z-30 w-[312px] max-h-[min(480px,64vh)] overflow-y-auto overscroll-contain rounded-[12px] border border-line bg-surface p-[6px] font-sans">
          {list?.providers.map((p, i) => <Group key={p.id} provider={p} choice={choice} first={!i} done={() => { setOpen(false); button.current?.focus(); }} />)}
        </div>
      )}
    </div>
  );
}

/** The models of a provider, or how to get its key when the site has none. */
function Group({ provider, choice, first, done }: { provider: Provider; choice: Choice; first: boolean; done: () => void }) {
  const agent = useWorkspace((s) => s.agent);
  const repo = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId)?.repo);
  const auth = siteKey(agent, provider.id)?.auth;
  const key = provider.keys.find((k) => k.auth === auth) ?? provider.keys[0];
  const locked = missing(agent, provider.id) !== null;
  const row = (m: Model) => {
    const on = choice.provider === provider.id && choice.model === m.id;
    return (
      <button
        key={m.id} type="button" role="radio" aria-checked={on} onClick={() => { api?.pickModel(provider.id, m.id); done(); }}
        className="nav-row w-full min-h-[32px] py-[5px] px-[8px] rounded-[8px] border-0 bg-transparent flex items-center gap-[10px] text-left text-[13px] leading-[18px] text-text"
      >
        <span className="flex-none">{m.name}</span>
        <span className="flex-1 min-w-0 truncate text-[12px] text-subtle">{m.hint}</span>
        {on && <Check size={13} sw={2.4} className="flex-none" />}
      </button>
    );
  };
  return (
    <section aria-label={provider.name} className={first ? '' : 'mt-[6px] pt-[6px] border-t border-line-soft'}>
      <div className="px-[8px] pt-[6px] pb-[4px] flex gap-[8px] whitespace-normal">
        <span className="h-[18px] grid place-items-center"><AgentMark provider={provider.id} size={14} on={!locked} /></span>
        <div className="min-w-0">
          <p className="text-[13px] leading-[18px] font-medium">{provider.name}</p>
          <p className="text-[12px] leading-[16px] text-muted text-pretty">{key.billing}</p>
        </div>
      </div>
      {!locked ? <div role="radiogroup" aria-label={provider.name + ' models'}>{provider.models.map(row)}</div> : (
        <div className="pl-[30px] pr-[8px] pt-[2px] pb-[8px] flex flex-col items-start gap-[8px] whitespace-normal text-[12px] leading-[18px] text-muted">
          <p>Save your {keyWord(key.auth)} on GitHub as <Code>{key.secret}</Code>{repo && <> in <Out href={secretsOf(repo)}>repository secrets</Out></>}</p>
          <button type="button" onClick={() => { done(); ui.addKey(provider.id); }} className="ease h-[28px] px-[10px] rounded-[7px] border border-line bg-transparent text-text text-[12px] hover:bg-surface-2">Add key</button>
        </div>
      )}
    </section>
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
