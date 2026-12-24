'use client';
import type { ReactNode } from 'react';
import { api, engine, ui } from '@/lib/store';
import { useView } from '@/lib/view';
import { pathView } from '@/lib/view/path';
import { previewView } from '@/lib/view/preview';
import { useAdded } from '../Grow';
import { Container, Revert } from '../icons';
import { Swap } from '../Swap';
import { Empty } from './Empty';
import { QUIET, Scroll } from './WindowParts';

/** Every version of the site in a card of its own, the live one first. The draft waits above for the approval, which is given in the chat only. */
export function DeploysWindow() {
  const { deploys, reviewing, shipping, problem } = useView((s, d) => ({
    deploys: previewView(s, d).deploys, reviewing: d.reviewing, shipping: s.shipping, problem: pathView(s, d)?.shipReason,
  }));
  const added = useAdded(deploys.map((x) => x.label));
  const draft = reviewing || shipping;
  if (!deploys.length && !draft) return <Empty picture="deploys" title="No versions yet">Approve a draft first</Empty>;
  return (
    <Scroll>
      {/* The line of the cross, so that no card gets under it. */}
      <h2 className="pr-[44px] text-[16px] leading-[24px] font-medium">{!deploys.length ? 'First version' : deploys.length === 1 ? '1 version' : deploys.length + ' versions'}</h2>
      <ul className="m-0 mt-[16px] p-0 list-none flex flex-col gap-[8px]">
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
          const look = `${CARD} ${live ? 'border-[#3a3a3a] bg-surface-2' : 'border-line-soft bg-surface'}`;
          const inside: ReactNode = (
            <>
              <Tile look={live ? 'live' : 'past'} />
              <span className="min-w-0 flex-1">
                <span className={'block truncate text-[14px] leading-[20px] ' + (live ? 'font-medium' : 'text-text-2')}>{dp.title}</span>
                <span className="block truncate text-[13px] leading-[20px] text-muted">{live && <><span className="text-ok">Live now</span> · </>}{dp.who} · {dp.when}</span>
              </span>
              {dp.canRollback && <button onClick={() => engine.rollback(dp.v)} className={QUIET}><Revert size={13} />Roll back</button>}
              <span className={'mono flex-none min-w-[24px] text-right text-[13px] ' + (live ? 'text-text' : 'text-subtle')}>{dp.label}</span>
            </>
          );
          return (
            <li key={dp.v} className={added(dp.label) ? 'rise' : ''}>
              {id && api
                ? <button onClick={() => void api?.openRequest(id)} title={dp.title} aria-label={`${dp.label}: ${dp.title}`} className={look + ' card-button w-full text-left'}>{inside}</button>
                : <div className={look}>{inside}</div>}
            </li>
          );
        })}
      </ul>
    </Scroll>
  );
}

const CARD = 'min-h-[64px] py-[11px] pl-[11px] pr-[16px] border rounded-[12px] flex items-center gap-[12px]';

const TILE = { live: 'bg-accent text-on-accent border-transparent', past: 'bg-surface-2 text-muted border-line', draft: 'text-text border-dashed border-[#4a4a4a]' };
const Tile = ({ look }: { look: keyof typeof TILE }) => <span className={'w-[40px] h-[40px] flex-none rounded-[8px] border grid place-items-center ' + TILE[look]}><Container size={20} sw={1.6} /></span>;
