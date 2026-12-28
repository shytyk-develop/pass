'use client';
import { useId, useState, type ReactNode } from 'react';
import { Fold, useFit } from '../../Fold';

/** What takes the height of its content softly, whenever `what` it is about changes. */
export function Fit({ what, className = '', children }: { what: unknown; className?: string; children: ReactNode }) {
  const box = useFit<HTMLDivElement>(what);
  return <div ref={box} className={'overflow-hidden ' + className}>{children}</div>;
}

export type Piece = { id: string; name: string; /** To know without opening it. */ hint?: ReactNode; body: ReactNode };

/** Long texts wait behind buttons, and one of them is open at a time. `about`: another thing, with the same buttons. `held`: which one it is, if it can be opened from elsewhere. */
export function Reveal({ pieces, start = null, held, about = '', className = '' }: { pieces: (Piece | false | null | undefined)[]; start?: string | null; held?: [string | null, (id: string | null) => void]; about?: string; className?: string }) {
  const own = useState<string | null>(start);
  const [chosen, setChosen] = held ?? own;
  const all = pieces.filter((p): p is Piece => !!p);
  const open = all.find((p) => p.id === chosen);
  // It is still to be read while it folds away.
  const [last, setLast] = useState(open?.id);
  if (open && open.id !== last) setLast(open.id);
  const shown = open ?? all.find((p) => p.id === last);
  const body = useId();
  if (!all.length) return null;
  return (
    <div className={className}>
      <div className="flex flex-wrap gap-[8px]">
        {all.map((p) => (
          <button
            key={p.id} onClick={() => setChosen(p.id === chosen ? null : p.id)} aria-expanded={p.id === chosen} aria-controls={body}
            className="geo-pick h-[32px] px-[12px] rounded-[8px] border-0 text-[13px] leading-[20px] font-medium whitespace-nowrap"
          >
            {p.name}{p.hint !== undefined && <span className="ml-[8px] font-normal text-subtle tabular-nums">{p.hint}</span>}
          </button>
        ))}
      </div>
      <Fold id={body} open={!!open} lazy>
        <Fit what={shown?.id + about}>
          <div key={shown?.id + about} className="geo-in pt-[16px] max-w-[640px] text-[14px] leading-[22px] text-text-2 [overflow-wrap:anywhere]">{shown?.body}</div>
        </Fit>
      </Fold>
    </div>
  );
}
