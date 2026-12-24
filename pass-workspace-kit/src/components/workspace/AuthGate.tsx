'use client';
import { useEffect, type ReactNode } from 'react';
import { checkSession } from '@/lib/auth';
import { useSession } from '@/lib/session';
import { Logo, Spinner } from './icons';
import { CenterScreen, LoginScreen } from './LoginScreen';

/** Shows the workspace to a signed-in person and the sign-in screen to everyone else. */
export function AuthGate({ children }: { children: ReactNode }) {
  const session = useSession();
  useEffect(() => { void checkSession(); }, []);

  if (session.status === 'in') return children;
  if (session.status === 'out') return <LoginScreen />;
  return (
    <CenterScreen>
      {session.status === 'checking' ? (
        <p role="status" className="flex items-center gap-[10px] text-muted"><Spinner />Connecting to Pass…</p>
      ) : (
        <div className="rise w-[380px] max-w-full p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]">
          <Logo size={44} />
          <div>
            <h1 className="text-[20px] leading-[26px] font-medium tracking-[-0.02em]">Pass isn’t answering</h1>
            <p role="alert" className="mt-[6px] text-muted">{session.message}</p>
          </div>
          <button onClick={() => void checkSession()} className="h-[40px] px-[14px] rounded-[8px] border-0 bg-accent text-on-accent font-semibold">Try again</button>
        </div>
      )}
    </CenterScreen>
  );
}
