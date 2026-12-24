'use client';
import { useState } from 'react';
import { Glow } from './Glow';

type Seen = { n: number; text: string };

/**
 * A line of text that changes softly: the old one leaves upwards while the new one comes from below, in the same place.
 * What it says at first is just there. `glow`: light passes over it, for work that is going on.
 */
export function Swap({ text, glow = false, className = '' }: { text: string; glow?: boolean; className?: string }) {
  const [now, setNow] = useState<Seen>({ n: 0, text });
  const [old, setOld] = useState<Seen | null>(null);
  if (now.text !== text) {
    setOld(now);
    setNow({ n: now.n + 1, text });
  }
  return (
    <span className={'grid min-w-0 ' + className}>
      {old && <span key={old.n} className="swap-out" aria-hidden="true" onAnimationEnd={() => setOld(null)}>{old.text}</span>}
      <span key={now.n} className="swap-in" data-first={now.n === 0}>{glow ? <Glow>{now.text}</Glow> : now.text}</span>
    </span>
  );
}
