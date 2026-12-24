'use client';
import { useEffect, useState, type ReactNode } from 'react';
import { LOGIN_URL } from '@/lib/auth';
import { ActionButton } from './ActionButton';
import { GitHubMark, Logo, Warn } from './icons';

/** ?login_error= set by GET /auth/github/callback. */
const ERRORS: Record<string, string> = {
  denied: 'Sign-in was cancelled on GitHub.',
  not_allowed: 'This GitHub account doesn’t have access to Pass.',
  state: 'That sign-in attempt has expired. Please try again.',
  github: 'GitHub didn’t complete the sign-in. Please try again.',
};

/** Rendered only in the browser, once the session check has answered. */
export function LoginScreen() {
  const [error] = useState(() => {
    const code = new URLSearchParams(window.location.search).get('login_error');
    return code && (ERRORS[code] || ERRORS.github);
  });
  const [leaving, setLeaving] = useState(false);
  // Back from GitHub without signing in: the browser may bring this page back as it was left.
  useEffect(() => {
    const back = (e: PageTransitionEvent) => { if (e.persisted) setLeaving(false); };
    window.addEventListener('pageshow', back);
    return () => window.removeEventListener('pageshow', back);
  }, []);
  // The message is about one attempt: a reload should not bring it back.
  useEffect(() => { if (error) window.history.replaceState(null, '', window.location.pathname); }, [error]);

  return (
    <CenterScreen>
      <div className="rise w-[380px] max-w-full p-[24px] border border-line-soft rounded-[16px] bg-surface flex flex-col gap-[18px]">
        <Logo size={44} splashTarget />
        <div>
          <h1 className="text-[24px] leading-[30px] font-medium tracking-[-0.02em]">Sign in to Pass</h1>
          <p className="mt-[6px] text-muted">Ask for a change to your website, check the draft and approve it.</p>
        </div>
        {error && (
          <p role="alert" className="py-[8px] px-[12px] rounded-[8px] border border-line flex items-center gap-[10px] text-[13px]" style={{ background: 'rgba(229,72,77,0.08)', borderColor: 'rgba(229,72,77,0.35)', color: '#ff8f92' }}>
            <Warn size={13} className="flex-none" />{error}
          </p>
        )}
        {/* A plain link: the browser itself has to leave for GitHub. */}
        <ActionButton
          href={LOGIN_URL} size="l" className="w-full" status={leaving ? 'busy' : 'idle'} busy="Opening GitHub…" done="" failed=""
          onClick={(e) => { if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) setLeaving(true); }}
        >
          <GitHubMark />Continue with GitHub
        </ActionButton>
      </div>
    </CenterScreen>
  );
}

export function CenterScreen({ children }: { children: ReactNode }) {
  return (
    <main className="bg-bg text-text min-h-screen p-[20px] grid place-items-center font-sans text-[14px] leading-[21px] antialiased">
      {children}
    </main>
  );
}
