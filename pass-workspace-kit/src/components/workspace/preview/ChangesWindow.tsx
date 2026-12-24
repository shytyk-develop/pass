'use client';
import { useState, type ReactNode } from 'react';
import { useView } from '@/lib/view';
import { workerName } from '@/lib/view/derive';
import type { Edit, Paint, Word } from '@/lib/view/edits';
import { pathView } from '@/lib/view/path';
import { changesView } from '@/lib/view/preview';
import { ArrowUpRight } from '../icons';
import { FileDrawing } from './Blocks';
import { Code } from './Code';
import { Empty } from './Empty';
import { Reveal, Scroll } from './WindowParts';

type File = ReturnType<typeof changesView>[number];
type Of<K extends Edit['kind']> = Extract<File['edits'][number], { kind: K }>;

/** Not solid enough to paint a block with. */
const SEE_THROUGH = / at \d+%$/;

/** Why there are no files to show, by the state of the step. */
const NONE: Record<string, [title: string, text?: string]> = {
  Saved: ['The changes are saved', 'They come with the draft'],
  'Rolled back': ['The changes were rolled back', 'Not on the live site any more'],
  'Not loaded yet': ['The changes are not loaded yet'],
};

/** What the request has changed: the code, and under it what that means for the site in words, colors and pictures. */
export function ChangesWindow() {
  const { files, step, who } = useView((s, d) => ({ who: workerName(s), files: changesView(s, d), step: pathView(s, d)?.changes }));
  if (!files.length) {
    const [title, text] = !step ? ['No changes yet', 'Send a request first']
      : step.state === 'run' || step.value === 'Waiting' ? ['No changes yet', who + ' is still working']
        : NONE[step.value] ?? ['Nothing was changed', 'The files are as they were'];
    return <Empty picture="changes" title={title}>{text}</Empty>;
  }
  return <Scroll>{files.map((f, i) => <Reveal key={f.path} i={i * 2} className={i ? 'mt-[32px] pt-[32px] border-t border-line-soft' : ''}><FileChange f={f} first={!i} /></Reveal>)}</Scroll>;
}

const of = <K extends Edit['kind']>(f: File, kind: K) => f.edits.filter((e) => e.kind === kind) as Of<K>[];

/** The first of them, and the rest on demand. */
function Few<T>({ list, max, className, children }: { list: T[]; max: number; className: string; children: (x: T, i: number) => ReactNode }) {
  const [all, setAll] = useState(false);
  if (!list.length) return null;
  return (
    <div>
      <div className={className}>{(all ? list : list.slice(0, max)).map(children)}</div>
      {!all && list.length > max && <button onClick={() => setAll(true)} className="mt-[8px] p-0 border-0 bg-transparent text-[13px] leading-[20px] text-muted hover:text-text underline decoration-[#5a5a5a] underline-offset-[4px]">{list.length - max} more</button>}
    </div>
  );
}

function FileChange({ f, first }: { f: File; first: boolean }) {
  const texts = of(f, 'text'), pictures = of(f, 'image'), links = of(f, 'link'), colors = of(f, 'color');
  const changed = colors.filter((c) => c.from && c.to), others = colors.filter((c) => !c.from || !c.to);
  const also = f.also.length > 1 ? f.also.slice(0, -1).join(', ') + ' and ' + f.also[f.also.length - 1] : f.also[0];
  const looks = changed.length + others.length + links.length > 0 || !!also;
  const said = texts.length + pictures.length > 0;
  return (
    <section>
      <div className={'flex items-center gap-[12px] ' + (first ? 'pr-[44px]' : '')}>
        <div className="w-[48px] flex-none [&>svg]:w-full [&>svg]:h-auto">
          <FileDrawing kind={f.kind} paints={[...new Set(colors.flatMap((c) => (c.to && !SEE_THROUGH.test(c.to.name) ? c.to.css : [])))]} />
        </div>
        <div className="min-w-0 flex-1 flex flex-wrap items-baseline gap-x-[12px]">
          <h3 className="text-[16px] leading-[24px] font-medium [overflow-wrap:anywhere]">{f.name}</h3>
          {f.is && <span className={'text-[13px] ' + (f.is === 'new' ? 'text-ok' : 'text-[#ff8589]')}>{f.is === 'new' ? 'New' : 'Deleted'}</span>}
          {f.path !== f.name && <span className="mono min-w-0 truncate text-[12px] leading-[20px] text-subtle">{f.path}</span>}
        </div>
        {f.lines.length > 0 && <span className="mono flex-none text-[12px] tabular-nums"><span className="text-ok">+{f.added}</span>{f.removed > 0 && <span className="ml-[8px] text-[#ff8589]">−{f.removed}</span>}</span>}
      </div>

      {f.lines.length > 0 && <Code path={f.path} lines={f.lines} fresh={f.is === 'new'} />}

      {(said || looks) && (
        <div className={'mt-[20px] grid gap-x-[32px] gap-y-[16px] ' + (said && looks ? '@min-[600px]:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]' : '')}>
          {said && (
            <div className="min-w-0 flex flex-col gap-[16px]">
              <Few list={texts} max={5} className="flex flex-col gap-[12px]">{(e, i) => <Proof key={i} e={e} />}</Few>
              <Few list={pictures} max={6} className="flex flex-wrap gap-[12px]">{(e) => <Picture key={e.path} e={e} named={f.kind !== 'image'} />}</Few>
            </div>
          )}
          {looks && (
            <div className="min-w-0 flex flex-col gap-[16px]">
              <Few list={changed} max={6} className={'grid gap-[12px] ' + (said ? '' : '@min-[620px]:grid-cols-2')}>{(c, i) => <Recolor key={i} c={c} />}</Few>
              {others.length > 0 && <Swatches list={others} fresh={!changed.length && !texts.length} />}
              <Few list={links} max={4} className="flex flex-col gap-[4px]">
                {(e, i) => (
                  <p key={i} className="flex items-center gap-[8px] text-[13px] leading-[20px] text-muted">
                    <ArrowUpRight size={14} className="flex-none" />
                    <span className="mono min-w-0 truncate text-[12px]">{e.from && <del className="mr-[8px] decoration-danger">{e.from}</del>}{e.to && <ins className="no-underline text-text">{e.to}</ins>}</span>
                  </p>
                )}
              </Few>
              {also && <p className="text-[13px] leading-[20px] text-muted">{f.edits.length ? 'Also ' + also : also.charAt(0).toUpperCase() + also.slice(1)}</p>}
            </div>
          )}
        </div>
      )}
      {!f.lines.length && !f.edits.length && <p className="mt-[12px] text-[13px] leading-[20px] text-muted">Too large to show here</p>}
    </section>
  );
}

/** In the margin: green has come, red is gone, white was rewritten. */
const BAR = { new: 'var(--ok)', old: 'var(--danger)', both: '#8a8a8a' };

const Words = ({ words }: { words: Word[] }) => words.map((w, i) => (
  <span key={i}>
    {i > 0 && ' '}
    {w.as === 'old' ? <del className="text-subtle decoration-danger">{w.text}</del> : w.as === 'new' ? <ins className="no-underline text-text">{w.text}</ins> : <span className="text-muted">{w.text}</span>}
  </span>
));

/** A text like an editor's proof: what is gone is struck out, what is new stands out from what has stayed. */
function Proof({ e }: { e: Of<'text'> }) {
  const only = e.words.length === 1 ? e.words[0].as : undefined;
  return (
    <div className="pl-[12px] border-l-2 text-[15px] leading-[24px] [overflow-wrap:anywhere]" style={{ borderColor: BAR[only ?? 'both'] }}>
      {e.apart ? (
        <>
          <del className="block text-subtle decoration-danger">{e.apart.old}</del>
          <ins className="block no-underline text-text">{e.apart.now}</ins>
        </>
      ) : <Words words={e.words} />}
    </div>
  );
}

/** The checks behind show through a color that is not solid. */
const paint = (p: Paint) => ({ background: `linear-gradient(${p.css},${p.css}), repeating-conic-gradient(#555 0 25%, #333 0 50%) 0 0/10px 10px` });

/** The old color and the new one, joined like the two parts of the logo. */
function Recolor({ c }: { c: Of<'color'> }) {
  return (
    <div className="flex items-center gap-[12px] min-w-0">
      <span className="flex-none flex gap-[2px]" aria-hidden="true">
        <span className="w-[24px] h-[40px] rounded-l-[8px] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.14)]" style={paint(c.from as Paint)} />
        <span className="w-[48px] h-[40px] rounded-r-[8px] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.14)]" style={paint(c.to as Paint)} />
      </span>
      <span className="min-w-0 text-[13px] leading-[20px]">
        <span className={'block truncate' + (c.what.startsWith('--') ? ' mono text-[12px]' : '')}>{c.what}{c.times > 1 && <span className="text-muted"> in {c.times} places</span>}</span>
        <span className="mono block text-[12px] text-muted [overflow-wrap:anywhere]"><del className="text-subtle decoration-danger">{c.from?.name}</del> <ins className="no-underline">{c.to?.name}</ins></span>
      </span>
    </div>
  );
}

function Swatches({ list, fresh }: { list: Of<'color'>[]; fresh: boolean }) {
  const once = [...new Map(list.map((c) => [((c.to ?? c.from) as Paint).css + !c.to, c])).values()];
  const row = (gone: boolean) => once.filter((c) => !c.to === gone);
  return [false, true].map((gone) => row(gone).length > 0 && (
    <div key={String(gone)} className="flex flex-wrap items-center gap-x-[12px] gap-y-[8px] text-[13px] leading-[20px] text-muted">
      <span className="flex gap-[4px]">
        {row(gone).slice(0, 10).map((c, i) => {
          const p = (c.to ?? c.from) as Paint;
          return <span key={i} title={c.what + ': ' + p.name} className="w-[24px] h-[24px] rounded-[6px] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.14)]" style={paint(p)} />;
        })}
      </span>
      {gone ? 'No longer used' : fresh ? 'Colors' : row(false).length > 1 ? 'New colors' : ((row(false)[0].to as Paint).name)}
    </div>
  ));
}

function Picture({ e, named }: { e: Of<'image'>; named: boolean }) {
  const [lost, setLost] = useState(false);
  return (
    <figure className="m-0 max-w-full">
      {/* The picture is on the person's own site: nothing here can make it smaller or faster. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {e.src && !lost && <img src={e.src} alt="" onError={() => setLost(true)} className="block max-w-full h-[136px] rounded-[8px] object-cover bg-surface-2" />}
      {named && <figcaption className="mono mt-[8px] truncate text-[12px] leading-[20px]">{e.gone ? <del className="text-subtle decoration-danger">{e.name}</del> : e.name}</figcaption>}
    </figure>
  );
}
