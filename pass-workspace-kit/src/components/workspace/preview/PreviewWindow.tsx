'use client';
import { useEffect, useState } from 'react';
import { useAction } from '@/lib/action';
import { ENGINE } from '@/lib/config';
import { useView } from '@/lib/view';
import { screenView } from '@/lib/view/preview';
import { ActionButton } from '../ActionButton';
import { Close, GitHubMark, SoftOk, Spinner } from '../icons';
import { Swap } from '../Swap';
import { CafeSite } from './CafeSite';
import { Empty } from './Empty';
import { Devices, PageWidth, Stage, useScreen } from './Stage';
import { QUIET, Reveal } from './WindowParts';

/** The window has grown by then: a site that loads would make it stutter. */
const GROWN_MS = 420;

/** The site on a screen of any width, from a computer to a phone. */
export function PreviewWindow() {
  const v = useView(screenView);
  const { status, start } = useAction();
  const screen = useScreen();
  if (v.run || v.failed || !v.seen) {
    return (
      <Empty
        picture="preview" title={v.run || v.failed ? <Swap text={v.title} glow={v.run} /> : 'No draft yet'}
        action={v.link && <a href={v.link} target="_blank" rel="noopener noreferrer" className={QUIET}><GitHubMark size={14} />This run</a>}
      >
        {v.run ? 'Opens here when ready' : v.failed ? v.reason && <p role="alert">{v.reason}</p> : 'Send a request first'}
      </Empty>
    );
  }
  const { url } = v;
  return (
    <div className="h-full flex flex-col">
      <h2 className="sr-only">{v.title}</h2>
      <Reveal i={0} className="flex-none p-[12px] pr-[56px] @min-[540px]/dock:pl-[20px] flex items-center gap-[12px]">
        <Devices screen={screen} />
        <PageWidth page={screen.page} />
        {url && <ActionButton size="s" look="plain" className="ml-auto" status={status} onClick={() => void start(() => navigator.clipboard.writeText(url))} busy="Copying…" done="Copied" failed="Not copied">Copy link</ActionButton>}
      </Reveal>
      <Reveal i={2} className="flex-1 min-h-0 pb-[12px]">
        <Stage screen={screen}>
          {ENGINE === 'mock' ? <CafeSite /> : url && <Site key={url} url={url} title={v.draft ? 'Draft' : 'Live site'} />}
        </Stage>
      </Reveal>
      {v.checks.length > 0 && (
        <Reveal i={4} className="flex-none px-[20px] pb-[12px]">
          <ul className="m-0 p-0 list-none flex flex-wrap justify-center gap-x-[20px] gap-y-[4px] text-[13px] leading-[20px] text-muted">
            {v.checks.map((c) => (
              <li key={c.name} title={c.detail} className="flex items-center gap-[8px]">
                {c.status === 'pass' ? <SoftOk /> : c.status === 'fail' ? <Close size={13} stroke="var(--danger)" /> : <Spinner size={13} />}{c.name}
              </li>
            ))}
          </ul>
        </Reveal>
      )}
    </div>
  );
}

function Site({ url, title }: { url: string; title: string }) {
  const [grown, setGrown] = useState(false);
  const [on, setOn] = useState(false);
  useEffect(() => { const id = setTimeout(() => setGrown(true), GROWN_MS); return () => clearTimeout(id); }, []);
  return grown && <iframe title={title} src={url} onLoad={() => setOn(true)} data-on={on} className="frame block w-full h-full border-0 bg-white" sandbox="allow-scripts allow-same-origin allow-forms" />;
}
