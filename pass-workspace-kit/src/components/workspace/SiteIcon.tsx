'use client';
import Image from 'next/image';
import { useState, type ReactNode } from 'react';

const SIDE = 16;

/** A dark mark without a background, which would be lost on this dark screen. */
function isLost(img: HTMLImageElement) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = SIDE;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) return false;
  let ink = 0, light = 0;
  try {
    ctx.drawImage(img, 0, 0, SIDE, SIDE);
    const { data } = ctx.getImageData(0, 0, SIDE, SIDE);
    for (let i = 0; i < data.length; i += 4) {
      const alpha = data[i + 3] / 255;
      ink += alpha;
      light += alpha * (0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]);
    }
  } catch { return false; }
  return ink > 0 && ink < SIDE * SIDE * 0.9 && light / ink < 75;
}

/** The site's own icon, the one browsers show in its tab. A site without one gets its first letter, or `instead`. */
export function SiteIcon({ src, initial = '', instead, size = 20 }: { src: string | null; initial?: string; instead?: ReactNode; size?: number }) {
  const [seen, setSeen] = useState<{ src: string; look: 'plain' | 'plate' | 'none' } | null>(null);
  const look = !src ? 'none' : seen?.src === src ? seen.look : 'wait';
  const shown = look === 'plain' || look === 'plate';
  return (
    <span aria-hidden="true" data-look={look} className="site-icon relative flex-none grid place-items-center overflow-hidden" style={{ width: size, height: size }}>
      {!shown && (instead ? <span className="site-instead absolute inset-0 grid place-items-center">{instead}</span> : <span className="site-letter absolute inset-0 grid place-items-center text-[11px] leading-none font-semibold text-text-2">{initial}</span>)}
      {src && look !== 'none' && (
        <Image
          key={src} src={src} alt="" width={size} height={size} unoptimized loading="eager" draggable={false}
          onLoad={(e) => setSeen({ src, look: isLost(e.currentTarget) ? 'plate' : 'plain' })} onError={() => setSeen({ src, look: 'none' })}
          className="site-picture w-full h-full object-contain"
        />
      )}
    </span>
  );
}
