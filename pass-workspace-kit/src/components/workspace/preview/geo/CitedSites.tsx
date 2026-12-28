'use client';
import { plural } from '@/lib/format';
import { screen } from '@/lib/geo-screen';
import { pagesOf, type AnswersVM, type CitedSite } from '@/lib/view/answers';
import { Spinner } from '../../icons';
import type { Texts } from './Answers';
import { Source, TEXT_BUTTON, Title } from './parts';
import { Asked, Ranking } from './Ranking';
import { Fit } from './Reveal';

/** Of one site: as many as in the report as a file. */
const PAGES = 5;
/** The line of a question in the table above. */
export const lineOf = (question: string) => 'line ' + question;

/** The question comes to the top, and the keyboard goes on from its first answer. */
function go(question: string) {
  const line = lineOf(question);
  screen.bring(line);
  document.querySelector<HTMLElement>(`[data-item="${CSS.escape(line)}"] button`)?.focus({ preventScroll: true });
}

/** Which sites the AI answers lean on: there it is worth being. */
export function CitedSites({ v, texts }: { v: AnswersVM; texts: Texts }) {
  const { cited } = v;
  if (!cited) return null;
  const answers = plural(cited.of, 'answer');
  return (
    <section className="mt-[12px]">
      <Title>Sites AI cites</Title>
      {cited.none ? <p className="text-muted">{cited.none}</p> : (
        <Ranking id="cited" row="answers" sites={cited.sites} own={cited.own} said={(n) => 'cited in ' + n + ' of ' + answers} note={'Cited in how many of ' + answers} inside={(s) => <Inside s={s} v={v} texts={texts} />} />
      )}
      {cited.by && <p className="mt-[4px] text-subtle">{cited.by}</p>}
      {cited.left && <p className="mt-[4px] text-subtle">{cited.left}</p>}
    </section>
  );
}

/** Where it is cited, and what of it. */
function Inside({ s, v, texts }: { s: CitedSite; v: AnswersVM; texts: Texts }) {
  const pages = pagesOf(s.name, v, texts.cells);
  return (
    <>
      <Asked of={s.questions.map((q) => ({ key: q.id, n: q.number, text: q.text, go: () => go(q.id) }))}>Cited for question</Asked>
      <p className="text-text-2"><span className="text-subtle">Cited by</span> {s.engines}</p>
      <Fit what={pages ? 'pages' : texts.error}>
        {pages ? (
          <ul className="m-0 p-0 list-none flex flex-col gap-[6px]">
            {pages.slice(0, PAGES).map((p) => <li key={p.url}><Source url={p.url} />{p.title && <span className="block [overflow-wrap:anywhere]">{p.title}</span>}</li>)}
            {pages.length > PAGES && <li className="text-subtle">{plural(pages.length - PAGES, 'more page')}</li>}
            {/* The answers have come from an older server, which does not say whose page it is. */}
            {!pages.length && <li><Source url={'https://' + s.name}>{s.name}</Source></li>}
          </ul>
        ) : texts.error ? <p role="alert" className="text-warn">{texts.error} <button onClick={texts.again} className={TEXT_BUTTON + ' ml-[6px]'}>Try again</button></p>
          : <p className="flex items-center gap-[8px]"><Spinner size={13} />Getting the pages</p>}
      </Fit>
    </>
  );
}
