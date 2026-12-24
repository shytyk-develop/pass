let timer: ReturnType<typeof setTimeout> | undefined;

/** The pointer rests on something for a moment: most likely it will be pressed. Passing over it does not count. */
export const onRest = (expect: () => void) => ({
  onPointerEnter: () => { clearTimeout(timer); timer = setTimeout(expect, 60); },
  onPointerLeave: () => clearTimeout(timer),
});
