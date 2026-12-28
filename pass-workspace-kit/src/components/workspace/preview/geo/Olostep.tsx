'use client';
import type { ReactNode } from 'react';
import { useAction } from '@/lib/action';
import { CREDITS } from '@/lib/audit';
import type { ApiGeo } from '@/lib/engine/client';
import { api, useWorkspace } from '@/lib/store';
import { ActionButton } from '../../ActionButton';
import { Code, secretsOf } from '../ProviderKeys';
import { Out } from '../WindowParts';

/** In the place of what only Olostep can tell: how its key gets into the repository. It never goes through Pass. */
export function OlostepKey({ olostep, children }: { olostep: ApiGeo['olostep']; /** What it is for. */ children: ReactNode }) {
  const { status, error, start } = useAction();
  const repo = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId)?.repo);
  return (
    <div className="max-w-[600px] flex flex-col items-start gap-[12px] text-[13px] leading-[20px] text-muted">
      <p>{children} The rest of the audit works without it.</p>
      {olostep.problem && (
        <p className="text-warn">{olostep.problem === 'missing' ? 'The last run found no key under this name in the repository’s secrets.' : 'Olostep didn’t accept the key on the last run. Create a new one and replace the old one.'}</p>
      )}
      <ol className="m-0 pl-[18px] list-decimal marker:text-subtle flex flex-col gap-[8px]">
        <li>Create an API key in your account at <Out href="https://www.olostep.com/">olostep.com</Out></li>
        <li>Save it on GitHub under the name <Code>{olostep.secret}</Code>{repo && <> <Out href={secretsOf(repo)}>Open repository secrets</Out></>}</li>
      </ol>
      <p>Your Olostep account pays: up to {CREDITS.google + CREDITS.answer * CREDITS.assistants} credits for each question. Never paste the key into Pass, not even in the chat.</p>
      <ActionButton size="s" look="plain" status={status} onClick={() => void start(() => api?.sayOlostep())} busy="Saving…" done="Got it" failed="Not saved">I’ve added it</ActionButton>
      {error && <p role="alert" className="text-warn [overflow-wrap:anywhere]">{error}</p>}
    </div>
  );
}
