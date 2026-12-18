'use client';
import { useMemo } from 'react';
import { useWorkspace } from '../store';
import type { WorkspaceState } from '../engine/types';
import { derive, type Derived } from './derive';

/** Subscribe to the store and compute a view-model for one area. */
export function useView<T>(fn: (s: WorkspaceState, d: Derived) => T): T {
  const s = useWorkspace();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => fn(s, derive(s)), [s]);
}
