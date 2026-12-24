import { client } from './engine/client';
import { setSession, useSession } from './session';

/** Page that starts the sign-in; GitHub then returns the browser to /workspace. */
export const LOGIN_URL = '/api/auth/github/login';

export async function checkSession() {
  setSession({ status: 'checking' });
  try {
    setSession({ status: 'in', user: await client.me() });
  } catch (err) {
    // On a 401 the client has already switched to the sign-in screen.
    if (useSession.getState().status === 'out') return;
    setSession({ status: 'error', message: err instanceof Error ? err.message : String(err) });
  }
}

export async function signOut() {
  await client.logout();
  setSession({ status: 'out' });
}
