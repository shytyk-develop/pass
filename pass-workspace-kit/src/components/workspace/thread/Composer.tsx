import { useEffect, useRef, type KeyboardEvent } from 'react';
import { bindComposer, focusIsFree, focusNow } from '@/lib/focus';
import type { Choice } from '@/lib/models';
import { engine, ui, useWorkspace } from '@/lib/store';
import type { TargetVM } from '@/lib/view/composer';
import { ArrowUp } from '../icons';
import { ModelPicker } from './ModelPicker';
import { TargetChip } from './TargetChip';

type ComposerVM = {
  draft: string; busy: boolean; canStop: boolean; awaiting: boolean; placeholder: string; composerHint: string; agentsChip: string; choice: Choice | null; target: TargetVM | null;
  composerBorder: string; composerGlow: string; sendBg: string; sendFg: string;
};

function onKey(e: KeyboardEvent<HTMLInputElement>) {
  if (e.nativeEvent.isComposing) return; // IME: Enter confirms the character, not the message
  const s = useWorkspace.getState();
  if (e.key === 'Enter') { e.preventDefault(); engine.submit(s.draft); return; }
  if (s.awaiting && !s.draft && /^[1-3]$/.test(e.key) && ui.answerOption(Number(e.key))) e.preventDefault();
}

export function Composer({ c }: { c: ComposerVM }) {
  // A question needs an answer: put the cursor where 1–3 and typing work.
  useEffect(() => {
    if (c.awaiting) focusNow('composer');
  }, [c.awaiting]);

  // The input is disabled while agents work and the browser drops its focus; give it back when they finish,
  // unless the user has moved on to something else meanwhile.
  const hadFocus = useRef(false);
  useEffect(() => {
    if (c.busy) { hadFocus.current ||= focusIsFree('composer'); return; }
    if (hadFocus.current && focusIsFree('composer')) focusNow('composer');
    hadFocus.current = false;
  }, [c.busy]);

  const target = c.target && <TargetChip target={c.target} />;
  const hint = <span className={'hidden flex-none' + (c.target ? ' @[500px]:inline' : ' @[400px]:inline') + ' whitespace-nowrap ml-auto text-[12px] text-subtle'}>{c.composerHint}</span>;
  return (
    <div className="flex-none pt-[12px] px-[16px] pb-[16px]">
      <div className="ease border rounded-[14px] bg-surface py-[10px] pr-[10px] pl-[14px]" style={{ borderColor: c.composerBorder, boxShadow: c.composerGlow }}>
        <input
          ref={bindComposer}
          aria-label="Message" value={c.draft} onChange={(e) => ui.setDraft(e.target.value)} onKeyDown={onKey}
          placeholder={c.placeholder} disabled={c.busy}
          className="w-full h-[30px] border-0 bg-transparent outline-none text-text text-[15px]"
        />
        {/* When it gets tight the hint goes first, then the target is cut short. The button always keeps its place. */}
        <div className="@container mt-[8px] flex items-center gap-[8px]">
          {c.choice
            ? <ModelPicker choice={c.choice} disabled={c.busy}>{target}{hint}</ModelPicker>
            : <><span className="mono ease h-[24px] px-[8px] rounded-[6px] bg-surface-2 text-muted text-[11px] inline-flex items-center flex-none whitespace-nowrap">{c.agentsChip}</span><span className="flex-1 min-w-0 flex items-center gap-[8px]">{target}{hint}</span></>}
          {c.canStop ? (
            <button onClick={() => engine.stop()} aria-label="Stop the agents" title="Stop" className="ease flex-none ml-auto @[400px]:ml-0 w-[32px] h-[32px] rounded-full border-0 bg-text grid place-items-center">
              <span className="w-[10px] h-[10px] rounded-[2px] bg-bg" />
            </button>
          ) : (
            <button
              onClick={() => { engine.submit(useWorkspace.getState().draft); focusNow('composer'); }} aria-label="Send" disabled={c.busy}
              className="ease flex-none ml-auto @[400px]:ml-0 w-[32px] h-[32px] rounded-full border-0 grid place-items-center"
              style={{ background: c.sendBg, color: c.sendFg }}
            >
              <ArrowUp size={15} sw={2.4} />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
