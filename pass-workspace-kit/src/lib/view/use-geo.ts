'use client';
import { useMemo } from 'react';
import { actsNow, usePlay } from '../play';
import { useWorkspace } from '../store';
import { derive } from './derive';
import { geoView } from './geo';

/** The GEO window and what the chat tells about an audit are two looks at the same thing. */
export function useGeo() {
  const s = useWorkspace();
  const shown = usePlay((p) => p.shown);
  return useMemo(() => geoView(s, derive(s), actsNow(s), shown), [s, shown]);
}
