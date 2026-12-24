import { AnimatePresence, motion } from 'motion/react';
import type { ReactNode } from 'react';

/** The shape of something that is on its way. */
export const Bone = ({ w, h = 10, className = '' }: { w: number | string; h?: number; className?: string }) => (
  <span className={'block flex-none rounded-[5px] bg-surface-2 ' + className} style={{ width: w, height: h }} />
);

/**
 * Lies over a part of the screen while another site takes its place: there at once, and it fades away when that site is ready.
 * After that it is not in the page at all: it must never be able to cover a site that is there. The parent has to be positioned.
 */
export const Veil = ({ on, className = 'inset-0', children }: { on: boolean; className?: string; children: ReactNode }) => (
  <AnimatePresence initial={false}>
    {on && (
      <motion.div key="veil" className={'veil absolute z-10 bg-bg overflow-hidden pointer-events-none ' + className} aria-hidden="true" initial={false} exit={{ opacity: 0 }} transition={{ duration: 0.32, ease: 'easeOut' }}>
        <div className="bones h-full">{children}</div>
      </motion.div>
    )}
  </AnimatePresence>
);

/** Rows of the history. */
export const HistoryBones = () => [128, 92, 148].map((w, i) => <div key={i} className="h-[48px] px-[8px] flex items-center justify-between"><span className="flex flex-col gap-[8px]"><Bone w={w} h={8} /><Bone w={72} h={6} /></span><Bone w={24} h={8} /></div>);

/** A message and its answer. */
export const ChatBones = () => (
  <div className="h-full px-[20px] pb-[12px] flex flex-col justify-end gap-[24px]">
    <div className="flex items-center gap-[12px]"><Bone w={28} h={28} /><Bone w="52%" /></div>
    <div className="flex gap-[12px]">
      <Bone w={28} h={28} />
      <div className="flex-1 pt-[9px] flex flex-col gap-[12px]"><Bone w="86%" /><Bone w="68%" /><Bone w="100%" h={96} className="mt-[4px] !rounded-[12px]" /></div>
    </div>
  </div>
);

/** A page. */
export const PageBones = () => (
  <div className="h-full p-[28px] flex flex-col gap-[14px]">
    <div className="mb-[36px] flex items-center gap-[16px]"><Bone w={88} h={12} /><span className="flex-1" /><Bone w={44} /><Bone w={44} /><Bone w={44} /></div>
    <Bone w="58%" h={28} /><Bone w="42%" h={28} /><Bone w="34%" className="mt-[8px]" />
    <div className="mt-[28px] flex-1 min-h-0 grid grid-cols-3 gap-[16px]">{[0, 1, 2].map((i) => <Bone key={i} w="100%" h={150} className="!rounded-[12px]" />)}</div>
  </div>
);
