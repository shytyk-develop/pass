// The row “AI answers”: what AI assistants say to the questions of the customers, and whether the site is in it. It is
// measured by itself, may take much longer than an audit, and is shown one assistant after the other.
import type { ApiAnswers, ApiCell, ApiGeo, ApiSaid } from '../engine/client';
import { day, hm, plural } from '../format';
import type { RowState, RowVM } from './geo';

/** What it is called, and how it looks: `good` and `bad` have a color. */
export type Tone = 'good' | 'plain' | 'quiet' | 'bad' | 'wait';
export const SAID: Record<ApiSaid, [name: string, tone: Tone]> = {
  cited: ['Cited', 'good'], named: ['Named', 'plain'], absent: ['Not mentioned', 'quiet'], not_shown: ['No overview', 'quiet'], failed: ['Failed', 'bad'], stopped: ['Stopped', 'quiet'], waiting: ['Waiting', 'wait'],
};
/** Short enough for a column. */
export const SHORT: Record<string, string> = { overview: 'AI Overview', aimode: 'AI Mode', chatgpt: 'ChatGPT' };

export type AnswersVM = {
  row: RowVM; /** null: nobody has been asked yet. */ last: ApiAnswers | null; going: boolean;
  /** “Cited in 2 of 9 answers”. */ total: string; /** What else there is to say about the number. */ more: string;
  /** Whether the assistants know the site by its name. It is not in the number. '': not asked, or no answer yet. */ byName: string;
  /** In short, for the head of the report and the chat: who names the site, and who has still to answer. null: nobody has been asked for this report. */ verdict: Verdict | null;
  questions: { id: string; text: string; byName: boolean; cells: ApiCell[] }[];
  /** Then and now, with their days. */ compared: { then: string; now: string; changed: string } | null;
  /** What goes on, or what has become of it. */ news: string; /** What has failed, and does not cost a second time. */ troubles: { name: string; why: string }[];
  spent: string; /** Different texts: another key for what is read once. */ version: string;
  /** Asking again: the most that it may take. 0: there are no questions. */ price: number; count: number; ready: boolean; /** Not now, and why. */ hold: string;
};

export type Verdict = { /** '': nobody has answered yet. */ title: string; /** Who else has answered, and “AI Mode is still to come”. */ sub: string; /** Both, for the chat. */ said: string[] };
const counted = (n: { cited: number; named: number; of: number }) => 'cited in ' + n.cited + ' of ' + n.of + (n.named ? ', named in ' + n.named : '');
const list = (names: string[]) => (names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1]);

/** Who names the site, by those that have answered: an assistant that is still to come is no “no”. */
function verdictOf(last: ApiAnswers): Verdict {
  const asked = last.questions.filter((q) => !q.by_name).map((q) => q.id);
  const all = last.engines.map((e) => {
    const cells = last.answers.filter((c) => c.engine === e.id && asked.includes(c.question));
    const answers = cells.filter((c) => ['cited', 'named', 'absent'].includes(c.status));
    return { name: SHORT[e.id] ?? e.name, waits: e.state === 'waiting', of: answers.length, named: answers.filter((c) => c.status !== 'absent').length, none: cells.length > 0 && cells.every((c) => c.status === 'not_shown') };
  });
  const names = (some: typeof all) => list(some.map((e) => e.name));
  const heard = all.filter((e) => e.of), yes = heard.filter((e) => e.named), no = heard.filter((e) => !e.named), waits = all.filter((e) => e.waits), none = all.filter((e) => e.none);
  const lost = all.filter((e) => !e.of && !e.waits && !e.none);
  const many = (some: typeof all, one: string, more: string) => (some.length === 1 ? one : more);
  const not = names(no) + many(no, ' doesn’t', ' don’t');
  const number = 'n ' + yes.reduce((n, e) => n + e.named, 0) + ' of ' + plural(yes.reduce((n, e) => n + e.of, 0), 'answer');
  const title = yes.length ? (yes.length === all.length ? 'All AI assistants' : names(yes)) + many(yes, ' names', ' name') + ' your site'
    : no.length === all.length ? 'No AI assistant names your site' : no.length ? not + ' name your site' : '';
  const rest = [
    yes.length && no.length ? not : '',
    waits.length ? names(waits) + (last.status === 'running' ? many(waits, ' is', ' are') + ' still to come' : many(waits, ' hasn’t', ' haven’t') + ' been read yet') : '',
    none.length ? 'Google shows no AI Overview for these questions' : '', lost.length ? names(lost) + ' gave no answer' : '',
  ].filter(Boolean);
  return { title, sub: [...(yes.length ? ['I' + number] : []), ...rest].join('. '), said: [...(title ? [title + (yes.length ? ' i' + number : '')] : []), ...rest].map((x) => x + '.') };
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
    return { ...base, row: { ...row, state, right: expected ? '' : olostep.ready ? 'Not asked yet' : olostep.problem ? 'The key doesn’t work' : 'Needs a key', asks: !!olostep.problem && !olostep.ready }, going: false, total: '', more: '', byName: '', verdict: null, questions: [], compared: null, news: '', troubles: [], spent: '', version: '' };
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
  const { compared, credits } = last;
  const today = day(Date.parse(last.asked_at), now);
  /** Twice on one day: then the time tells them apart. */
  const once = !!compared && day(Date.parse(compared.until), now) === today;
  const named = (at: string) => day(Date.parse(at), now) + (once ? ' at ' + hm(Date.parse(at)) : '');
  const looked = compared && [...new Set([named(compared.since), named(compared.until)])].join(' to ');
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
    more: [total.named ? 'Named without a link in ' + total.named : '', waiting.length ? list(waiting.map((e) => SHORT[e.id] ?? e.name)) + (going ? ' still to come' : ' not read yet') : ''].filter(Boolean).join('. '),
    byName: last.by_name?.of ? 'Found by name in ' + (last.by_name.cited + last.by_name.named) + ' of ' + plural(last.by_name.of, 'answer') : '',
    verdict: own || going ? verdictOf(last) : null,
    questions: last.questions.map((q) => ({ id: q.id, text: q.text, byName: q.by_name, cells: last.answers.filter((c) => c.question === q.id) })),
    compared: compared && {
      then: looked + ': ' + counted(compared.before), now: named(last.asked_at) + ': ' + counted(compared.now),
      changed: (compared.changed ? plural(compared.changed, 'answer') + ' changed' : 'Nothing changed') + (seen.length > compared.now.of ? '. Only answers that came both times are compared' : ''),
    },
    news: last.stopping ? 'Stopping. What Olostep has already begun may still be finished and paid for'
      : going && last.next_look ? list(waiting.map((e) => SHORT[e.id] ?? e.name)) + (waiting.length === 1 ? ' is' : ' are') + ' not ready yet. Pass looks again at ' + hm(Date.parse(last.next_look)) + ', and you can close this window'
      : going ? 'Each assistant shows up here as soon as it is ready. The report doesn’t wait for them'
      : doubtful.length ? 'Olostep didn’t confirm the stop for ' + list(doubtful.map((e) => SHORT[e.id] ?? e.name)) + ', so these answers may still be made and paid for'
      : last.status === 'stopped' && stopped.length ? 'Stopped: ' + plural(sum('canceled'), 'question') + ' taken back' + (sum('running') ? ', and ' + sum('running') + ' already under way may still be paid for' : '')
      : unread ? 'What is ordered is kept. ' + (last.retry_credits ? 'Trying again reads it, and asks only those who were never asked' : 'Trying again only reads it') : '',
    troubles: last.can_retry ? [] : reasons,
    spent: credits.known || credits.unknown || !going
      ? 'Olostep took ' + plural(credits.known, 'credit') + ' of at most ' + credits.limit + (credits.unknown ? '. For ' + plural(credits.unknown, 'assistant') + ' it hasn’t said' : '') : 'Up to ' + credits.limit + ' credits at Olostep',
    version: last.id + engines.map((e) => e.state + e.asked_at).join(),
  };
}
