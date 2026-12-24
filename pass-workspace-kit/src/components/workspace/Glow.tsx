import { inPhase } from '@/lib/phase';

/**
 * Text with light passing over it, for work that is going on. A bright copy of the text is seen through a window with
 * soft edges. The window moves one way and the copy moves back by as much, so the text stands still. Only transforms
 * change: the browser moves the layers without drawing them again, and the light never stutters while the page is busy.
 * At both ends of the loop the window is outside the text, so there is no seam.
 */
export function Glow({ children, on = true }: { children: string; on?: boolean }) {
  return (
    <span className="glow">
      {children}
      <span ref={inPhase} className="glow-window" data-on={on} data-text={children} aria-hidden="true" />
    </span>
  );
}
