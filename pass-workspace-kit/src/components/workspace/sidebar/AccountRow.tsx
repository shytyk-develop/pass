'use client';
import { useAction } from '@/lib/action';
import { signOut } from '@/lib/auth';
import { personOf, useSession } from '@/lib/session';
import { ActionButton } from '../ActionButton';
import { Avatar } from '../Avatar';
import { SignOut } from '../icons';

/** The signed-in person and the way out. Nothing in demo mode, where nobody signs in. */
export function AccountRow() {
  const session = useSession();
  const { status, error, start } = useAction();
  if (session.status !== 'in') return null;
  const p = personOf(session.user);

  return (
    <div className="flex-none py-[12px] pl-[18px] pr-[12px]">
      <div className="flex items-center gap-[8px]">
        <Avatar src={p.avatar} initials={p.initials} size={24} />
        <p title={'@' + session.user.login} className="flex-1 min-w-0 text-[13px] text-text-2 whitespace-nowrap overflow-hidden text-ellipsis">{p.name}</p>
        <ActionButton
          size="icon" look="ghost" title="Sign out" status={status} onClick={() => void start(signOut)}
          busy="Signing out…" done="Signed out" failed="Not signed out"
        >
          <SignOut size={15} />
        </ActionButton>
      </div>
      {error && <p role="alert" className="rise mt-[6px] text-[12px] text-danger">Couldn’t sign out. Try again.</p>}
    </div>
  );
}
