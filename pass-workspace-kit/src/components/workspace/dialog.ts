/** Closes a window the way it came in; the `close` event follows. */
export async function closeDialog(d: HTMLDialogElement | null) {
  if (!d?.open) return;
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const timing: KeyframeAnimationOptions = { duration: 260, easing: 'cubic-bezier(.4,0,.2,1)', fill: 'forwards' };
    d.animate([{ opacity: 1 }, { opacity: 0 }], { ...timing, pseudoElement: '::backdrop' });
    await d.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(.985)' }], timing).finished.catch(() => {});
  }
  d.close();
}
