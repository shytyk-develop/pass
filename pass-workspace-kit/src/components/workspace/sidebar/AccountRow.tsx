'use client';
import { useState } from 'react';
import { signOut } from '@/lib/auth';
import { personOf, useSession } from '@/lib/session';
import { Avatar } from '../Avatar';
import { SignOut } from '../icons';

/** The signed-in person and the way out. Nothing in demo mode, where nobody signs in. */
export function AccountRow() {
  const session = useSession();
  const [state, setState] = useState<'idle' | 'leaving' | 'failed'>('idle');
  if (session.status !== 'in') return null;
  const p = personOf(session.user);

  const leave = async () => {
    setState('leaving');
    try { await signOut(); } catch { setState('failed'); }
  };

  return (
    <div className="flex-none border-t border-line-soft py-[10px] pl-[14px] pr-[10px]">
      <div className="flex items-center gap-[10px]">
        <Avatar src={p.avatar} initials={p.initials} />
        <div className="flex-1 min-w-0 leading-[17px]">
          <p title={p.name} className="text-[13px] font-medium whitespace-nowrap overflow-hidden text-ellipsis">{p.name}</p>
          <p title={session.user.login} className="text-[11px] text-subtle whitespace-nowrap overflow-hidden text-ellipsis">@{session.user.login}</p>
        </div>
        <button
          onClick={() => void leave()} disabled={state === 'leaving'} title="Sign out" aria-label="Sign out"
          className="ease row w-[30px] h-[30px] flex-none rounded-[7px] border-0 bg-transparent text-muted grid place-items-center disabled:opacity-50"
        >
          <SignOut size={15} />
        </button>
      </div>
      {state === 'failed' && <p role="alert" className="mt-[6px] text-[12px] text-warn">Couldn’t sign out. Try again.</p>}
    </div>
  );
}
