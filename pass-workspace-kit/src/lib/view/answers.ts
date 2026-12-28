// The row “AI answers”: what AI assistants say to the questions of the customers, and whether the site is in it. It is
// measured by itself, may take much longer than an audit, and is shown one assistant after the other.
import type { ApiAnswers, ApiCell, ApiCellText, ApiCitedSite, ApiGeo, ApiSaid } from '../engine/client';
import { day, hm, plural } from '../format';
import type { Kind } from '../geo-screen';
import type { RowState, RowVM } from './geo';

/** What it is called, and how it looks: `good` and `bad` have a color. */
export type Tone = 'good' | 'plain' | 'quiet' | 'bad' | 'wait';
export const SAID: Record<ApiSaid, [name: string, tone: Tone]> = {
  cited: ['Cited', 'good'], named: ['Named', 'plain'], absent: ['Not mentioned', 'quiet'], not_shown: ['No overview', 'quiet'], failed: ['Failed', 'bad'], stopped: ['Stopped', 'quiet'], waiting: ['Waiting', 'wait'],
};
/** What is said of this one. */
export const saidOf = (c: ApiCell): [name: string, tone: Tone] => (c.repeats ? ['Repeats your ' + c.repeats, 'quiet'] : SAID[c.status]);
/** Short enough for a column. */
export const SHORT: Record<string, string> = { overview: 'AI Overview', aimode: 'AI Mode', chatgpt: 'ChatGPT' };

export type AnswersVM = {
  row: RowVM; /** null: nobody has been asked yet. */ last: ApiAnswers | null; going: boolean;
  /** “Cited in 2 of 9 answers”. */ total: string; /** What else there is to say about the number. */ more: string;
  /** Whether the assistants know the site by its name. It is not in the number. '': not asked, or no answer yet. */ byName: string;
  /** In short, for the head of the report and the chat: who names the site, and who has still to answer. null: nobody has been asked for this report. */ verdict: Verdict | null;
  questions: { id: string; text: string; byName: boolean; /** null: it asks for the name, or the server is older and does not say. */ number: number | null; cells: ApiCell[] }[];
  /** Which sites the answers lean on. null: there is no answer yet, or the server is older and does not say. */ cited: CitedVM | null;
  /** Then and now, with their days. */ compared: { then: string; now: string; changed: string } | null;
  /** What goes on, or what has become of it. */ news: string; /** What has failed, and does not cost a second time. */ troubles: { name: string; why: string }[];
  /** Answers that are not certain. '': none. */ unsure: string; /** The names of the site are only suggested, so an answer with one of them does not count yet. */ suggested: boolean;
  spent: string; /** Different texts: another key for what is read once. */ version: string;
  /** Asking again: the most that it may take. 0: there are no questions. */ price: number; count: number; ready: boolean; /** Not now, and why. */ hold: string;
};

/** `count`: in so many of the answers. `questions` and `engines`: in which. */
export type CitedSite = { id: string; name: string; count: number; kinds: Kind[]; questions: { id: string; number: number; text: string }[]; engines: string };
export type CitedVM = {
  sites: CitedSite[]; own: number; of: number; /** Said instead of the list. */ none: string;
  /** Who has been counted, as long as it is not everybody. */ by: string; /** Sources that are not in the list. */ left: string;
};
/** What is open in the row: a site, and not an answer. */
export const CITES = 'cites ';
const KIND: Record<ApiCitedSite['kind'], Kind[]> = { competitor: ['rival'], place: ['place'], other: [] };

export type Verdict = { /** '': nobody has answered yet. */ title: string; /** Who else has answered, and “AI Mode is still to come”. */ sub: string; /** Both, for the chat. */ said: string[] };
const counted = (n: { cited: number; named: number; of: number }) => 'cited in ' + n.cited + ' of ' + n.of + (n.named ? ', named in ' + n.named : '');
const list = (names: string[]) => (names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1]);

/** An answer has come, whatever it says. */
export const came = (c: ApiCell) => ['cited', 'named', 'absent'].includes(c.status);

/** Who has answered, and what there is to say about the others. */
function heardOf(last: ApiAnswers) {
  const asked = last.questions.filter((q) => !q.by_name).map((q) => q.id);
  const all = last.engines.map((e) => {
    const cells = last.answers.filter((c) => c.engine === e.id && asked.includes(c.question));
    const answers = cells.filter(came);
    return { name: SHORT[e.id] ?? e.name, waits: e.state === 'waiting', of: answers.length, named: answers.filter((c) => c.status !== 'absent').length, check: answers.filter((c) => c.repeats || c.unsure).length, none: cells.length > 0 && cells.every((c) => c.status === 'not_shown') };
  });
  const names = (some: typeof all) => list(some.map((e) => e.name));
  const heard = all.filter((e) => e.of), waits = all.filter((e) => e.waits), none = all.filter((e) => e.none), lost = all.filter((e) => !e.of && !e.waits && !e.none);
  const many = (some: typeof all, one: string, more: string) => (some.length === 1 ? one : more);
  const others = [
    waits.length ? names(waits) + (last.status === 'running' ? many(waits, ' is', ' are') + ' still to come' : many(waits, ' hasn’t', ' haven’t') + ' been read yet') : '',
    none.length ? 'Google shows no AI Overview for these questions' : '', lost.length ? names(lost) + ' gave no answer' : '',
  ].filter(Boolean);
  return { all, heard, waits, others, names, many };
}

/** Who names the site or its owner, by those that have answered: an assistant that is still to come is no “no”. */
function verdictOf(last: ApiAnswers): Verdict {
  const { all, heard, others, names, many } = heardOf(last);
  const yes = heard.filter((e) => e.named), no = heard.filter((e) => !e.named);
  const not = names(no) + many(no, ' doesn’t', ' don’t');
  const number = 'n ' + yes.reduce((n, e) => n + e.named, 0) + ' of ' + plural(yes.reduce((n, e) => n + e.of, 0), 'answer');
  const title = yes.length ? (yes.length === all.length ? 'All AI assistants' : names(yes)) + many(yes, ' names', ' name') + ' you'
    : no.length === all.length ? 'No AI assistant names you' : no.length ? not + ' name you' : '';
  const check = heard.reduce((n, e) => n + e.check, 0);
  const rest = [...(yes.length && no.length ? [not] : []), ...(check ? [plural(check, 'answer') + ' to check'] : []), ...others];
  return { title, sub: [...(yes.length ? ['I' + number] : []), ...rest].join('. '), said: [...(title ? [title + (yes.length ? ' i' + number : '')] : []), ...rest].map((x) => x + '.') };
}

function citedOf(last: ApiAnswers): CitedVM | null {
  const { total: { of, cited: own }, cited_sites: found, cited_left_out: left, questions } = last;
  if (!of || !found || !left) return null;
  const { all, heard, waits, others, names } = heardOf(last);
  const missing = [left.hidden ? plural(left.hidden, 'source') + ' without an address' : '', left.more ? (left.hidden ? left.more : plural(left.more, 'source')) + ' that didn’t fit' : ''].filter(Boolean);
  return {
    own, of, none: found.length || own ? '' : 'These answers cite no sites' + (missing.length ? ' that can be shown' : ''),
    sites: found.map((s) => ({
      id: CITES + s.host, name: s.host, count: s.answers, kinds: KIND[s.kind], engines: list(last.engines.filter((e) => s.engines.includes(e.id)).map((e) => SHORT[e.id] ?? e.name)),
      questions: questions.flatMap((q) => (q.number && s.questions.includes(q.id) ? [{ id: q.id, number: q.number, text: q.text }] : [])),
    })),
    by: heard.length < all.length ? [(waits.length ? 'Counted so far: ' : 'Counted: ') + names(heard), ...others].join('. ') : '',
    left: missing.length ? 'Not in the list, cited or not: ' + list(missing) : '',
  };
}

/** The answer itself, once it is there. */
export const textOf = (c: ApiCell, texts: ApiCellText[] | null) => texts?.find((x) => x.question === c.question && x.engine === c.engine && x.asked_at === c.asked_at && x.status === c.status);

/** The pages of a site that the answers cite, those that come up most first: as `_cited` in backend/app/geo/answers.py, which also says what site a page belongs to. null: the answers are not all there yet. */
export function pagesOf(host: string, v: AnswersVM, texts: ApiCellText[] | null): { url: string; title: string }[] | null {
  const pages = new Map<string, { url: string; title: string; cells: Set<ApiCell> }>();
  for (const c of v.questions.flatMap((q) => (q.byName ? [] : q.cells.filter(came)))) {
    const whole = textOf(c, texts);
    if (!whole) return null;
    for (const s of whole.sources) {
      if (!s.cited || s.site !== host) continue;
      const key = s.url.replace(/^https?:\/\/(?:www\.)?|\/$/gi, '');
      const page = pages.get(key) ?? pages.set(key, { url: s.url, title: '', cells: new Set() }).get(key)!;
      page.title ||= s.title;
      page.cells.add(c);
    }
  }
  return [...pages.values()].sort((a, b) => b.cells.size - a.cells.size);
}

/** `auditing`: an audit goes on, and may be about to ask them itself. */
export function answersView(geo: ApiGeo, now: number, auditing: boolean): AnswersVM {
  const { run, olostep } = geo;
  // While an audit goes on, not what was there before it. That comes back if the audit asks nobody.
  const expected = auditing && !!run?.credits;
  const own = !!geo.answers && (!run || Date.parse(geo.answers.asked_at) >= Date.parse(run.created_at));
  // One that still goes on stays, whoever has begun it: it is paid for, and can be stopped.
  const last = expected && !own && geo.answers?.status !== 'running' ? null : geo.answers;
  const row: RowVM = { id: 'answers', name: 'AI answers', state: 'skip', right: '', asks: false, since: null, reason: null, retry: null, side: true, older: false };
  const base = {
    last, price: olostep.answers_credits, count: geo.questions.length, ready: olostep.ready,
    hold: auditing ? 'Wait until the audit is done' : '',
  };
  if (!last) {
    const state: RowState = expected ? 'wait' : 'skip';
    return { ...base, row: { ...row, state, right: expected ? '' : olostep.ready ? 'Not asked yet' : olostep.problem ? 'The key doesn’t work' : 'Needs a key', asks: !!olostep.problem && !olostep.ready }, going: false, total: '', more: '', byName: '', verdict: null, questions: [], cited: null, compared: null, news: '', troubles: [], unsure: '', suggested: false, spent: '', version: '' };
  }

  const { total, engines } = last;
  const going = last.status === 'running';
  const waiting = engines.filter((e) => e.state === 'waiting');
  const bad = engines.filter((e) => e.why && ['failed', 'gone'].includes(e.state));
  const unread = !going && waiting.length > 0;
  const short = 'Cited in ' + total.cited + ' of ' + total.of;
  const state: RowState = going ? 'run' : last.status === 'failed' || bad.length ? 'warn' : last.status === 'stopped' ? 'skip' : total.cited ? 'ok' : 'warn';
  /** One reason for several of them is said once. */
  const reasons = [...new Set(bad.map((e) => e.why ?? ''))].map((why) => ({ name: list(bad.filter((e) => e.why === why).map((e) => e.name)), why }));
  const why = last.error ?? (last.can_retry ? reasons.map((r) => r.name + ': ' + r.why).join('. ') || null : null);
  const seen = last.answers.filter((c) => c.before);
  const named = new Set(last.questions.filter((q) => q.by_name).map((q) => q.id));
  /** They have the name or the address only as the question has it: a person has to read them. */
  const check = (byName: boolean) => last.answers.filter((c) => c.repeats && named.has(c.question) === byName).length;
  const unsure = last.answers.filter((c) => c.unsure).length;
  const { compared, credits } = last;
  const today = day(Date.parse(last.asked_at), now);
  /** Twice on one day: then the time tells them apart. */
  const once = !!compared && day(Date.parse(compared.until), now) === today;
  const dated = (at: string) => day(Date.parse(at), now) + (once ? ' at ' + hm(Date.parse(at)) : '');
  const looked = compared && [...new Set([dated(compared.since), dated(compared.until)])].join(' to ');
  const stopped = engines.filter((e) => e.canceled !== null || e.running !== null);
  /** Olostep was to take them back, and has not said that it did. */
  const doubtful = engines.filter((e) => e.state === 'stopped' && e.why);
  const sum = (key: 'canceled' | 'running') => stopped.reduce((n, e) => n + (e[key] ?? 0), 0);
  return {
    ...base, going,
    row: {
      ...row, state, name: going ? 'Asking AI assistants' : row.name, asks: last.status === 'failed', since: going && !total.of ? Date.parse(last.asked_at) : null,
      right: total.of ? short : going ? '' : last.status === 'failed' ? 'Not finished' : last.status === 'stopped' ? 'Stopped' : 'No answers', reason: why,
      retry: last.can_retry && olostep.ready ? { what: 'answers', credits: last.retry_credits } : null,
    },
    total: total.of ? short + (total.of === 1 ? ' answer' : ' answers') : going ? 'No answers yet' : 'No answers',
    more: [total.named ? 'Named without a link to your site in ' + total.named : '', check(false) ? check(false) + ' to check' : '', waiting.length ? list(waiting.map((e) => SHORT[e.id] ?? e.name)) + (going ? ' still to come' : ' not read yet') : ''].filter(Boolean).join('. '),
    byName: last.by_name?.of ? 'Found by name in ' + (last.by_name.cited + last.by_name.named) + ' of ' + plural(last.by_name.of, 'answer') + (check(true) ? ', ' + check(true) + ' to check' : '') : '',
    verdict: own || going ? verdictOf(last) : null,
    // An older server has the question about the name wherever it was written.
    questions: [...last.questions].sort((a, b) => Number(a.by_name) - Number(b.by_name)).map((q) => ({ id: q.id, text: q.text, byName: q.by_name, number: q.number ?? null, cells: last.answers.filter((c) => c.question === q.id) })),
    cited: citedOf(last),
    compared: compared && {
      then: looked + ': ' + counted(compared.before), now: dated(last.asked_at) + ': ' + counted(compared.now),
      changed: (compared.changed ? plural(compared.changed, 'answer') + ' changed' : 'Nothing changed') + (seen.length > compared.now.of ? '. Only answers that came both times are compared' : ''),
    },
    news: last.stopping ? 'Stopping. What Olostep has already begun may still be finished and paid for'
      : going && last.next_look ? list(waiting.map((e) => SHORT[e.id] ?? e.name)) + (waiting.length === 1 ? ' is' : ' are') + ' not ready yet. Pass looks again at ' + hm(Date.parse(last.next_look)) + ', and you can close this window'
      : going ? 'Each assistant shows up here as soon as it is ready. The report doesn’t wait for them'
      : doubtful.length ? 'Olostep didn’t confirm the stop for ' + list(doubtful.map((e) => SHORT[e.id] ?? e.name)) + ', so these answers may still be made and paid for'
      : last.status === 'stopped' && stopped.length ? 'Stopped: ' + plural(sum('canceled'), 'question') + ' taken back' + (sum('running') ? ', and ' + sum('running') + ' already under way may still be paid for' : '')
      : unread ? 'What is ordered is kept. ' + (last.retry_credits ? 'Trying again reads it, and asks only those who were never asked' : 'Trying again only reads it') : '',
    troubles: last.can_retry ? [] : reasons,
    unsure: unsure ? plural(unsure, 'answer') + (unsure === 1 ? ' is' : ' are') + ' not certain. Pass keeps the first part of an answer, and these were cut before your names were confirmed. The next check reads them whole' : '',
    suggested: !!geo.names && !geo.names.confirmed && last.country === geo.customers.country && last.language === geo.customers.language,
    spent: credits.known || credits.unknown || !going
      ? 'Olostep took ' + plural(credits.known, 'credit') + ' of at most ' + credits.limit + (credits.unknown ? '. For ' + plural(credits.unknown, 'assistant') + ' it hasn’t said' : '') : 'Up to ' + credits.limit + ' credits at Olostep',
    version: last.id + (last.names ?? []).join() + engines.map((e) => e.state + e.asked_at).join(),
  };
}
