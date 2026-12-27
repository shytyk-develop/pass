'use client';
import type { ReactNode } from 'react';
import { useAction } from '@/lib/action';
import { useNow } from '@/lib/now';
import { api } from '@/lib/store';
import type { GeoReport } from '@/lib/view/geo';
import { ActionButton } from '../../ActionButton';
import { Check, Close, Spinner } from '../../icons';
import { SIDE } from './parts';

type Run = NonNullable<GeoReport['run']>;
type Step = Run['steps'][number];

const minutes = (ms: number) => (ms < 60_000 ? 'under a minute' : Math.floor(ms / 60_000) + ' min');

/** “Running · 3 min”. The times are GitHub's own: a step has begun when it has begun there. */
function said(step: Step, now: number): string {
  const from = step.started_at ? Date.parse(step.started_at) : null;
  const to = step.finished_at ? Date.parse(step.finished_at) : null;
  const took = from !== null && to !== null && to > from ? ' · ' + minutes(to - from) : '';
  switch (step.state) {
    case 'waiting': return 'Waiting';
    case 'running': return 'Running' + (from === null ? '' : ' · ' + minutes(Math.max(0, now - from)));
    case 'done': return 'Done' + took;
    case 'failed': return 'Failed' + took;
    case 'skipped': return 'Skipped';
    case 'stopped': return 'Stopped';
  }
}

const SIGN: Record<Step['state'], ReactNode> = {
  waiting: <span className="block w-[7px] h-[7px] rounded-full bg-[#4a4a4a]" />, running: <Spinner size={14} />, done: <Check size={14} sw={2.4} className="text-ok" />,
  failed: <Close size={14} sw={2.4} className="text-[#ff8589]" />, skipped: <span className="block w-[8px] h-[2px] rounded-full bg-[#4a4a4a]" />, stopped: <span className="block w-[8px] h-[8px] rounded-[2px] bg-[#6b6b6b]" />,
};

/** The audit step by step. What a step has given stays when another one fails. */
export function Steps({ run }: { run: Run }) {
  const now = useNow(run.steps.some((s) => s.state === 'running'));
  const again = useAction();
  return (
    <section className={SIDE + ' py-[14px] border-b border-line-soft'} aria-label="Steps of the audit">
      <ol className="m-0 p-0 list-none flex flex-col gap-[10px]">
        {run.steps.map((step) => (
          <li key={step.id} className="flex items-start gap-[10px] text-[13px] leading-[20px]">
            <span aria-hidden="true" className="w-[16px] h-[20px] flex-none grid place-items-center">{SIGN[step.state]}</span>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap gap-x-[8px]"><span className="text-text font-medium">{step.name}</span><span className="text-muted tabular-nums">{said(step, now)}</span></span>
              <span className={'block [overflow-wrap:anywhere] ' + (step.state === 'failed' ? 'text-[#ff8589]' : 'text-subtle')}>{step.error ?? step.what}</span>
            </span>
          </li>
        ))}
      </ol>
      {(run.can_retry || run.older) && (
        <div className="mt-[12px] flex flex-wrap items-center gap-x-[12px] gap-y-[8px] text-[13px] leading-[20px]">
          {run.can_retry && <ActionButton size="s" look="plain" status={again.status} onClick={() => void again.start(() => api?.retryAudit())} busy="Starting…" done="Started" failed="Not started">Try again</ActionButton>}
          <p className="flex-1 min-w-[180px] text-muted">{[run.can_retry && 'Repeats what didn’t finish, and what builds on it', run.older && 'What it has not given is below from an earlier audit'].filter(Boolean).join('. ')}</p>
          {again.error && <p role="alert" className="basis-full text-[#ff8589] [overflow-wrap:anywhere]">{again.error}</p>}
        </div>
      )}
    </section>
  );
}
