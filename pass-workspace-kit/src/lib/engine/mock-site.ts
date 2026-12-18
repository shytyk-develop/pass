// What the mock engine knows about the drawn café site, next to the workspace store:
// which part of the page each card changes, the tweaks asked for in revisions, and where
// “Book a table” leads (the answer to Pass's question).
import { create } from 'zustand';
import type { PatchKey, Tweak } from './mock-data';

export type MockSite = {
  href: string;
  cards: Record<number, { patch: PatchKey | null; tweak: Tweak }>;
};

export const useMockSite = create<MockSite>()(() => ({ href: '#book', cards: {} }));
