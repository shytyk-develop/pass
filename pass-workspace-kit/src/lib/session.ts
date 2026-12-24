import { create } from 'zustand';
import { ENGINE, USER } from './config';

/** UserOut in backend/app/schemas.py. */
export type ApiUser = { id: string; login: string; name: string | null; avatar_url: string | null };

/** Who is signed in. Used in `api` mode only: the demo needs no sign-in. */
export type Session =
  | { status: 'checking' }
  | { status: 'in'; user: ApiUser }
  | { status: 'out' }
  /** The API did not answer, so it is not known whether the person is signed in. */
  | { status: 'error'; message: string };

export const useSession = create<Session>()(() => ({ status: 'checking' }));

export const setSession = (s: Session) => useSession.setState(s, true);

/** A person as the screen shows them. */
export type Person = { name: string; short: string; who: string; initials: string; avatar: string | null };

export function personOf(u: ApiUser): Person {
  const name = u.name?.trim() || u.login;
  const words = name.split(/\s+/);
  const initials = words.slice(0, 2).map((w) => [...w][0]).join('').toUpperCase();
  return { name, short: words[0], who: name, initials, avatar: u.avatar_url };
}

/** The person using this screen: the signed-in user, or the demo's own in `mock` mode. */
export function me(): Person {
  const s = useSession.getState();
  if (ENGINE === 'mock') return USER;
  return s.status === 'in' ? personOf(s.user) : { name: 'You', short: 'You', who: 'You', initials: '', avatar: null };
}
