import { create } from 'zustand';
import { reason } from './action';
import { client, type ApiRepos } from './engine/client';
import { useSession } from './session';

/** The repositories that Pass may change. Kept, so the window that shows them opens with them. */
type Repos = {
  data: ApiRepos | null;
  /** Nothing more will be known about what each one is built with. */
  settled: boolean;
  error: string;
};
const NOTHING: Repos = { data: null, settled: false, error: '' };
const FRESH_MS = 10_000;

export const useRepos = create<Repos>()(() => NOTHING);

let turn = 0;
let readAt = 0;

/** The list comes first, what each repository is built with may take seconds more. */
export async function readRepos() {
  const mine = ++turn;
  const put = (s: Partial<Repos>) => { if (mine === turn) useRepos.setState(s); };
  readAt = Date.now();
  let whole = false;
  const [quick, all] = await Promise.allSettled([
    client.getRepos(false).then((data) => { if (!whole) put({ data, settled: data.repos.every((r) => r.is_site !== null), error: '' }); }),
    client.getRepos(true).then((data) => { whole = true; put({ data, settled: true, error: '' }); }),
  ]);
  if (all.status === 'fulfilled') return;
  if (quick.status === 'fulfilled') return put({ settled: true });
  if (mine === turn) readAt = 0;
  put({ error: reason(all.reason) });
  throw all.reason;
}

/** The window is about to open, or has just opened. */
export function expectRepos() {
  if (Date.now() - readAt > FRESH_MS) void readRepos().catch(() => {}); // the window shows the error
}

// The next person at this screen has other repositories.
useSession.subscribe((s) => {
  if (s.status !== 'out') return;
  turn++;
  readAt = 0;
  useRepos.setState(NOTHING);
});
