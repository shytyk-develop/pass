/**
 * A ref for things that move in a loop. All loops count from the same moment, so when one element takes over from
 * another (the spinner of the next step, say), the movement goes on instead of starting again.
 */
export function inPhase(node: Element | null) {
  node?.getAnimations?.({ subtree: true }).forEach((a) => {
    if (a.effect?.getTiming().iterations === Infinity) a.startTime = 0;
  });
}
