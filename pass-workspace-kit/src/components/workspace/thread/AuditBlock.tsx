'use client';
import { useState } from 'react';
import { screen, useScreen } from '@/lib/geo-screen';
import { ui } from '@/lib/store';
import { hm } from '@/lib/format';
import type { Act } from '@/lib/view/acts';
import { useGeo } from '@/lib/view/use-geo';
import { me } from '@/lib/session';
import { Fold } from '../Fold';
import { Glow } from '../Glow';
import { ArrowRight } from '../icons';
import { LiveLogo } from '../LiveLogo';
import { PersonMessage } from './PersonMessage';

/** While it goes on, the chat has so many of the last lines. */
const LAST = 10;
const LINK = 'ease self-start border-0 bg-transparent p-0 rounded-[4px] text-[14px] leading-[20px] font-medium text-text inline-flex items-center gap-[8px] hover:text-white';

const List = ({ acts, fade = false }: { acts: Act[]; fade?: boolean }) => (
  <ul className="m-0 p-0 list-none flex flex-col gap-[6px] text-[13px] leading-[18px]">
    {acts.map((a, i) => (
      <li key={a.id} className="geo-new flex gap-[12px]" title={a.text}>
        <span className="flex w-full min-w-0 gap-[12px] transition-opacity duration-300 motion-reduce:transition-none" style={{ opacity: fade ? Math.min(1, 0.3 + ((i + 1 + LAST - acts.length) / LAST) * 0.8) : 1 }}>
          <span className="w-[66px] flex-none text-subtle">{a.verb}</span><span className="min-w-0 truncate text-text-2">{a.text}</span>
        </span>
      </li>
    ))}
  </ul>
);

/** An audit in the chat: what it is doing right now, and afterwards what has come of it. The report itself is in the GEO window. */
export function AuditBlock() {
  const { report, host } = useGeo();
  const log = useScreen((s) => s.log);
  const run = report?.run;
  // What is in the log stays the same while it shuts.
  const [whole, setWhole] = useState(log);
  if (report && (report.busy ? whole : log && !whole)) setWhole(!report.busy);
  if (!report || !run) return null;
  const person = me();
  const { acts, first } = report;
  return (
    <div className="flex flex-col gap-[22px]">
      <PersonMessage who={person.name} initials={person.initials} avatar={person.avatar} text="Run full audit" time={hm(Date.parse(run.created_at))} />
      <div className="flex gap-[12px]">
        <span className="w-[28px] h-[28px] flex-none grid place-items-center"><LiveLogo size={26} live={report.busy} drawing={false} /></span>
        <div className="flex-1 min-w-0 pt-[4px]">
          {report.busy ? <p className="text-[14px] leading-[20px] text-muted [overflow-wrap:anywhere]"><Glow>{(run.stopping ? 'Stopping the audit of ' : 'Auditing ') + host}</Glow></p>
            : acts.length > 0 && <p className="text-[14px] leading-[20px] text-text-2 tabular-nums">{acts.length} {acts.length === 1 ? 'action' : 'actions'}{report.took && ' in ' + report.took}</p>}
          <Fold open={!report.busy && acts.length > 0} lazy>
            <div className="pt-[12px]"><button onClick={screen.toggleLog} aria-expanded={log} aria-controls="audit-log" className={LINK}>{log ? 'Hide' : 'Show'}<ArrowRight size={14} className={'geo-turn ' + (log ? 'rotate-90' : '')} /></button></div>
          </Fold>
          {/* While it goes on, the last lines. Afterwards all of them, for whoever asks. */}
          <Fold id="audit-log" open={report.busy || log} lazy live={report.busy}>
            {whole ? <div className="mt-[12px] max-h-[430px] overflow-y-auto overscroll-contain" tabIndex={0} role="region" aria-label="All actions of the audit"><List acts={acts} /></div>
              : <div data-live="true" className="pt-[12px]"><List acts={acts.slice(-LAST)} fade /></div>}
          </Fold>
          <Fold open={!report.busy} lazy>
            <div className={'flex flex-col gap-[12px] ' + (acts.length ? 'pt-[12px]' : '')}>
              {report.summary && <p className="text-[14px] leading-[21px] text-text-2 [overflow-wrap:anywhere]">{report.summary}</p>}
              {first && <button onClick={() => { ui.openPanel('geo'); screen.show('fix', first); }} className={LINK}>Answer now<ArrowRight size={14} /></button>}
            </div>
          </Fold>
        </div>
      </div>
    </div>
  );
}
