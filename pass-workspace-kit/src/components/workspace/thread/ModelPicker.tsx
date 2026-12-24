import { useEffect, useId, useRef, useState, type FocusEvent, type KeyboardEvent } from 'react';
import { focusNow } from '@/lib/focus';
import { MODELS, modelName, type ClaudeModel } from '@/lib/models';
import { api } from '@/lib/store';
import { Check, UpDown } from '../icons';

/** Which Claude does the next change: a chip with the current one that opens a list above it. */
export function ModelPicker({ model, disabled }: { model: ClaudeModel; disabled: boolean }) {
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  /** The highlighted row; null while the list is closed. */
  const [at, setAt] = useState<number | null>(null);
  if (disabled && at !== null) setAt(null);
  const open = at !== null;

  const show = () => setAt(Math.max(0, MODELS.findIndex((m) => m.id === model)));
  const close = () => setAt(null);
  const pick = (m: ClaudeModel) => { api?.pickModel(m); close(); focusNow('composer'); };

  useEffect(() => {
    if (!open) return;
    list.current?.focus();
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setAt(null); };
    const onBlur = () => setAt(null); // a click inside the site preview: its iframe keeps the click to itself
    document.addEventListener('pointerdown', onDown);
    window.addEventListener('blur', onBlur);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      window.removeEventListener('blur', onBlur);
    };
  }, [open]);

  function onKey(e: KeyboardEvent) {
    if (at === null || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === 'Tab') { close(); button.current?.focus(); return; } // the browser moves on from the chip
    const last = MODELS.length - 1;
    const byLetter = MODELS.findIndex((m) => m.name[0].toLowerCase() === e.key.toLowerCase());
    if (e.key === 'ArrowDown') setAt(at === last ? 0 : at + 1);
    else if (e.key === 'ArrowUp') setAt(at === 0 ? last : at - 1);
    else if (e.key === 'Home') setAt(0);
    else if (e.key === 'End') setAt(last);
    else if (e.key === 'Enter' || e.key === ' ') pick(MODELS[at].id);
    else if (e.key === 'Escape') { close(); button.current?.focus(); }
    else if (byLetter >= 0) setAt(byLetter);
    e.preventDefault();
    e.stopPropagation(); // N and 1–3 mean something else on the rest of the screen
  }

  // Without a relatedTarget the focus went to nothing in particular: Safari does that for a click on the chip.
  const onBlur = (e: FocusEvent) => { if (e.relatedTarget && !root.current?.contains(e.relatedTarget)) close(); };

  return (
    <div ref={root} className="relative flex-none">
      <button
        ref={button} type="button" disabled={disabled}
        aria-label={'Claude model: ' + modelName(model)} aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? id : undefined}
        onClick={() => (open ? close() : show())}
        onKeyDown={(e) => { if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); show(); } }}
        className={'mono ease h-[24px] pl-[8px] pr-[5px] rounded-[6px] border-0 text-[11px] inline-flex items-center gap-[4px] whitespace-nowrap '
          + (disabled ? 'bg-surface-2 text-muted' : 'text-text hover:bg-line ' + (open ? 'bg-line' : 'bg-surface-2'))}
      >
        {modelName(model)}<UpDown size={11} />
      </button>
      {at !== null && (
        <ul
          ref={list} id={id} role="listbox" aria-label="Claude model" tabIndex={-1} aria-activedescendant={id + MODELS[at].id}
          onKeyDown={onKey} onBlur={onBlur}
          className="rise absolute z-20 left-0 bottom-full mb-[8px] w-[250px] m-0 p-[4px] list-none rounded-[10px] border border-line bg-surface outline-none"
          style={{ animationDuration: '.18s', boxShadow: '0 16px 40px -12px rgba(0,0,0,0.9)' }}
        >
          {MODELS.map((m, i) => (
            <li
              key={m.id} id={id + m.id} role="option" aria-selected={m.id === model}
              onClick={() => pick(m.id)} onPointerMove={() => setAt(i)}
              className={'py-[7px] px-[10px] rounded-[7px] flex items-center gap-[10px] cursor-pointer ' + (i === at ? 'bg-surface-2' : '')}
            >
              <span className="min-w-0 flex-1">
                <span className="block text-[13px] leading-[18px] text-text">{m.name}</span>
                <span className="block text-[12px] leading-[16px] text-muted">{m.hint}</span>
              </span>
              {m.id === model && <Check size={13} className="flex-none" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
