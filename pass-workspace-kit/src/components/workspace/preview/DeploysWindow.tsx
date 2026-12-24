'use client';
import type { ReactNode } from 'react';
import type { Target } from '@/lib/engine/types';
import { api, ui } from '@/lib/store';
import { useView } from '@/lib/view';
import { pathView } from '@/lib/view/path';
import { previewView } from '@/lib/view/preview';
import { useAdded } from '../Grow';
import { ArrowUpRight, Container, Revert } from '../icons';
import { Swap } from '../Swap';
import { Empty } from './Empty';
import { QUIET, Scroll } from './WindowParts';

const count = (n: number) => (!n ? 'First version' : n === 1 ? '1 version' : n + ' versions');

/**
 * Every version of the site in a card of its own, the live one first, and at the end the site from before Pass. What is on
 * its way waits above. A draft is approved in the chat only.
 */
export function DeploysWindow() {
  const { deploys, notBuilt, before, free, reviewing, shipping, problem, restore } = useView((s, d) => ({
    ...previewView(s, d).versions, reviewing: d.reviewing, shipping: s.shipping, problem: pathView(s, d)?.shipReason, restore: s.restore,
  }));
  const added = useAdded(deploys.map((x) => x.label));
  const draft = !restore && (reviewing || shipping);
  if (!deploys.length && !draft && !before) return <Empty picture="deploys" title="No versions yet">Approve a draft first</Empty>;
  const back = (target: Target) => (
    <button onClick={() => ui.setTarget(target)} disabled={!free} title={free ? undefined : 'Wait until the current work is done'} className={QUIET + ' relative flex-none disabled:opacity-50'}>
      <Revert size={13} />Restore
    </button>
  );
  return (
    <Scroll>
      {/* The line of the cross, so that no card gets under it. */}
      <h2 className="pr-[44px] text-[16px] leading-[24px] font-medium">{count(deploys.length)}</h2>
      <ul className="m-0 mt-[16px] p-0 list-none flex flex-col gap-[8px]">
        {restore && (shipping || restore.error) && (
          <li className={CARD + ' border-dashed border-[#4a4a4a]'}>
            <Tile look="draft"><Revert size={18} /></Tile>
            <span className="min-w-0 flex-1">
              <span className="block text-[14px] leading-[20px] font-medium"><Swap text={shipping ? 'Going back to ' + place(restore.name) : 'Going back to ' + place(restore.name) + ' did not work out'} glow={shipping} /></span>
              {shipping
                ? <span className="block text-[13px] leading-[20px] text-muted">The hosting builds it as a new version</span>
                : <span role="alert" className="block text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">{restore.error}</span>}
            </span>
          </li>
        )}
        {draft && (
          <li className={CARD + ' border-dashed border-[#4a4a4a] flex-wrap'}>
            <Tile look="draft" />
            <span className="min-w-0 flex-1 basis-[160px]">
              <span className="block text-[14px] leading-[20px] font-medium"><Swap text={shipping ? 'Going live' : problem ? 'The draft did not go live' : 'Your draft is ready to go live'} glow={shipping} /></span>
              {!shipping && (problem ? <span role="alert" className="block text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">{problem}</span> : <span className="block text-[13px] leading-[20px] text-muted">Approve it in the chat</span>)}
            </span>
            {!shipping && <button onClick={ui.showResult} className={QUIET}>Show in chat</button>}
          </li>
        )}
        {deploys.map((dp, i) => {
          const live = i === 0;
          const { id } = dp;
          return (
            <li key={dp.v} className={`${CARD} relative flex-wrap ${live ? 'border-[#3a3a3a] bg-surface-2' : 'border-line-soft bg-surface'} ${id && api ? 'card-button' : ''} ${added(dp.label) ? 'rise' : ''}`}>
              {/* The whole card opens the request. The buttons lie above it. */}
              {id && api && <button onClick={() => void api?.openRequest(id)} aria-label={`${dp.label}: ${dp.title}`} className="absolute inset-0 rounded-[12px] border-0 bg-transparent" />}
              <Tile look={live ? 'live' : 'past'} />
              <span className="min-w-0 flex-1 basis-[160px]">
                <span title={dp.title} className={'block truncate text-[14px] leading-[20px] ' + (live ? 'font-medium' : 'text-text-2')}>{dp.title}</span>
                <span className="block truncate text-[13px] leading-[20px] text-muted">{live && <><span className="text-ok">Live now</span> · </>}{dp.who} · {dp.when}</span>
                {live && notBuilt.map((x) => (
                  <span key={x.id} className="block text-[13px] leading-[20px] text-[#ff8589] [overflow-wrap:anywhere]">“{x.title}” was added after it, but did not finish going live</span>
                ))}
              </span>
              <span className="flex-none flex items-center gap-[8px]">
                {dp.url && <a href={dp.url} target="_blank" rel="noopener noreferrer" aria-label={'View ' + dp.label} className={QUIET + ' relative'}>View<ArrowUpRight size={12} /></a>}
                {dp.canRestore && back({ v: dp.v, id: id ?? null })}
                <span className={'mono min-w-[24px] text-right text-[13px] ' + (live ? 'text-text' : 'text-subtle')}>{dp.label}</span>
              </span>
            </li>
          );
        })}
        {before && (
          <li className={CARD + ' border-line-soft bg-surface'}>
            <Tile look="past" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[14px] leading-[20px] text-text-2">Before Pass</span>
              <span className="block truncate text-[13px] leading-[20px] text-muted">The site before the first change</span>
            </span>
            {back({ v: 0, id: null })}
          </li>
        )}
      </ul>
    </Scroll>
  );
}

const place = (name: string) => (name === 'before Pass' ? 'the site before Pass' : name);

const CARD = 'min-h-[64px] py-[11px] pl-[11px] pr-[16px] border rounded-[12px] flex items-center gap-[12px]';

const TILE = { live: 'bg-accent text-on-accent border-transparent', past: 'bg-surface-2 text-muted border-line', draft: 'text-text border-dashed border-[#4a4a4a]' };
const Tile = ({ look, children }: { look: keyof typeof TILE; children?: ReactNode }) => (
  <span className={'w-[40px] h-[40px] flex-none rounded-[8px] border grid place-items-center ' + TILE[look]}>{children ?? <Container size={20} sw={1.6} />}</span>
);
