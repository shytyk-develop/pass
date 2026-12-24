import Image from 'next/image';
import { useState } from 'react';

/** Round picture, or the initials when there is none or it does not load. */
export function Avatar({ src, initials, size = 28 }: { src?: string | null; initials: string; size?: number }) {
  const [broken, setBroken] = useState<string | null>(null);
  return (
    <span className="flex-none rounded-full bg-surface-2 border border-line grid place-items-center overflow-hidden text-[10px]" style={{ width: size, height: size }}>
      {src && src !== broken
        ? <Image src={src} alt="" width={size} height={size} unoptimized onError={() => setBroken(src)} className="w-full h-full object-cover" />
        : initials}
    </span>
  );
}
