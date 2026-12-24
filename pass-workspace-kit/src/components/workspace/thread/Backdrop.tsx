import { LOGO_BACK, LOGO_FRONT, LOGO_VIEW_BOX } from '@/lib/logo-shape';

/** The outline of the logo behind an empty chat. `leaves`: the chat has just begun, and it fades away behind the first message. */
export const Backdrop = ({ on, leaves }: { on: boolean; leaves: boolean }) => (
  <div aria-hidden="true" className="absolute inset-0 overflow-hidden pointer-events-none grid place-items-center">
    <svg data-on={on} data-leaves={leaves} width={240} height={240} viewBox={LOGO_VIEW_BOX} className="backdrop">
      {[LOGO_BACK, LOGO_FRONT].map((d) => <path key={d} d={d} vectorEffect="non-scaling-stroke" />)}
    </svg>
  </div>
);
