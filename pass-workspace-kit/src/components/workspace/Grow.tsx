import { useState, type CSSProperties, type ReactNode } from 'react';

/** Tells what was added after the list was first shown: only that comes in with motion. */
export function useAdded(keys: string[]): (key: string) => boolean {
  const [first] = useState(() => new Set(keys));
  return (key) => !first.has(key);
}

/** A row that makes room for itself when it is added, and gives it back when it is `gone`. */
export function Grow({ added, gone = false, style, children }: { added: boolean; gone?: boolean; style?: CSSProperties; children: ReactNode }) {
  return (
    <div className="grow-row grid" data-added={added} data-gone={gone} aria-hidden={gone} style={{ ...style, gridTemplateRows: gone ? '0fr' : '1fr' }}>
      <div className="min-h-0 overflow-hidden">
        <div className="grow-in" style={{ opacity: gone ? 0 : 1 }}>{children}</div>
      </div>
    </div>
  );
}

/** Folds its content away and back. */
export function Fold({ open, children }: { open: boolean; children: ReactNode }) {
  return (
    <div className="fold grid" style={{ gridTemplateRows: open ? '1fr' : '0fr' }}>
      <div className="min-h-0 overflow-hidden" inert={!open}>{children}</div>
    </div>
  );
}
