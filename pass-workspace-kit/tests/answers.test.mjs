// `npm test`. The row “AI answers” from what a server sends, and from what an older one does: the window and the server
// are not published in the same moment. Node reads TypeScript itself from 22.18 on, but for the endings of the imports.
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

registerHooks({
  resolve(name, context, next) {
    const found = next(/^\.{1,2}\//.test(name) && !/\.\w+$/.test(name) ? name + '.ts' : name, context);
    return found.url.endsWith('.ts') ? { ...found, format: 'module-typescript' } : found;
  },
});
const { answersView, pagesOf, saidOf } = await import('../src/lib/view/answers.ts');

const AT = '2026-01-01T10:00:00Z', NOW = Date.parse('2026-01-01T12:00:00Z');
const ENGINES = [['overview', 'Google AI Overview'], ['aimode', 'Google AI Mode'], ['chatgpt', 'ChatGPT']];
const engine = ([id, name], state = 'ready') => ({ id, name, state, why: null, asked_at: AT, seconds: 20, credits: 9, canceled: null, running: null, done: null });
const cell = (question, id, status) => ({ question, engine: id, status, why: null, asked_at: AT, in_sources: false, similar: false, before: null });

/** The owner has asked for the name in the middle of the list. An older server leaves it there. */
const older = () => ({
  id: 'a1', status: 'done', stopping: false, error: null, asked_at: AT, next_look: null, country: 'NL', language: 'en', run_url: null,
  questions: [{ id: 'q1', text: 'Where can a team have lunch?', by_name: false }, { id: 'q2', text: 'Who is Cafe?', by_name: true }, { id: 'q3', text: 'What does a lunch cost?', by_name: false }],
  engines: ENGINES.map((e) => engine(e)),
  answers: ['q1', 'q2', 'q3'].flatMap((q) => ENGINES.map(([id]) => cell(q, id, q === 'q2' || (q === 'q1' && id === 'chatgpt') ? 'cited' : q === 'q3' && id === 'overview' ? 'not_shown' : 'absent'))),
  total: { cited: 1, named: 0, of: 5 }, by_name: { cited: 3, named: 0, of: 3 }, compared: null,
  credits: { limit: 27, known: 27, unknown: 0 }, can_retry: false, retry_credits: 0,
});
const newer = () => {
  const { questions: [lunch, name, price], ...rest } = older();
  return {
    ...rest, questions: [{ ...lunch, number: 1 }, { ...price, number: 2 }, { ...name, number: null }],
    cited_sites: [{ host: 'guide.example', kind: 'place', answers: 3, questions: ['q1', 'q3'], engines: ['aimode', 'chatgpt'] }], cited_left_out: { hidden: 2, more: 1 },
  };
};
const view = (answers, geo = {}) => answersView({ run: null, customers: { country: 'NL', language: 'en' }, ...geo, questions: answers.questions, olostep: { ready: true, problem: null, secret: 'OLOSTEP_API_KEY', audit_credits: 30, answers_credits: 27 }, answers }, NOW, false);

test('an older server: the row is as it was, without the sites that are cited', () => {
  const v = view(older());
  assert.equal(v.cited, null);
  assert.equal(v.row.right, 'Cited in 1 of 5');
  assert.equal(v.byName, 'Found by name in 3 of 3 answers');
  assert.deepEqual(v.questions.map((q) => [q.id, q.byName, q.number, q.cells.length]), [['q1', false, null, 3], ['q3', false, null, 3], ['q2', true, null, 3]]);
});

test('an older server: nothing else is different', () => {
  const bare = (v) => ({ ...v, last: null, cited: null, questions: v.questions.map((q) => ({ ...q, number: null })) });
  assert.deepEqual(bare(view(older())), bare(view(newer())));
});

test('each of the new fields can be missing by itself', () => {
  for (const field of ['cited_sites', 'cited_left_out']) assert.equal(view({ ...newer(), [field]: undefined }).cited, null, field);
  const v = view({ ...newer(), questions: older().questions });
  assert.deepEqual(v.cited.sites[0].questions, []); // without numbers there is nothing to lead to
  assert.equal(v.questions[2].byName, true);
});

test('a new server: the sites, with the numbers of their questions', () => {
  const { cited, questions } = view(newer());
  assert.deepEqual(questions.map((q) => q.number), [1, 2, null]);
  assert.deepEqual(cited, {
    own: 1, of: 5, none: '', by: '', left: 'Not in the list, cited or not: 2 sources without an address and 1 that didn’t fit',
    sites: [{ id: 'cites guide.example', name: 'guide.example', count: 3, kinds: ['place'], engines: 'AI Mode and ChatGPT', questions: [{ id: 'q1', number: 1, text: 'Where can a team have lunch?' }, { id: 'q3', number: 2, text: 'What does a lunch cost?' }] }],
  });
});

test('the pages of a site come from the sources that are cited, but not for the question about the name', () => {
  const v = view(newer());
  // Which site it is, the server says: there `en.` and the country of the customers are taken away.
  const source = (url, cited = true, title = '', site = 'guide.example') => ({ url, title, cited, site });
  const sources = {
    'q1 aimode': [source('https://guide.example/best'), source('https://guide.example/seen', false), source('https://nl.guide.example/best')],
    'q1 chatgpt': [source('https://guide.example/one', true, 'One'), source('http://www.guide.example/best/', true, 'The best'), source('https://jobs.guide.example/', true, '', 'jobs.guide.example'), source('https://cafe.example/', true, '', null)],
    'q2 chatgpt': [source('https://guide.example/name')],
  };
  const texts = older().answers.map((c) => ({ ...c, text: 'x', cut: false, searched: true, sources: sources[c.question + ' ' + c.engine] ?? [], more_sources: 0, hidden: 0 }));
  assert.equal(pagesOf('guide.example', v, null), null);
  assert.deepEqual(pagesOf('guide.example', v, texts).map((p) => [p.url, p.title]), [['https://guide.example/best', 'The best'], ['https://nl.guide.example/best', ''], ['https://guide.example/one', 'One']]);
  // An older server does not say it. Then there are no pages, and nothing breaks.
  assert.deepEqual(pagesOf('guide.example', v, texts.map((c) => ({ ...c, sources: c.sources.map(({ url, title, cited }) => ({ url, title, cited })) }))), []);
});

/** As the server counts it once the owner has confirmed the names. `changes`: by question and assistant. */
const withNames = (changes, more = {}) => {
  const plain = newer();
  const answers = plain.answers.map((c) => ({ ...c, names: [], below: false, repeats: null, unsure: false, ...changes[c.question + ' ' + c.engine] }));
  return { ...plain, names: ['Jan Voorbeeld'], answers, ...more };
};

test('a confirmed name: the row says that you are named, and what is still to check', () => {
  const v = view(withNames({
    'q1 aimode': { status: 'named', names: ['Jan Voorbeeld'] }, 'q3 chatgpt': { unsure: true },
    'q2 overview': { status: 'absent', repeats: 'name' }, 'q2 aimode': { status: 'absent', repeats: 'address' },
  }, { total: { cited: 1, named: 1, of: 5 }, by_name: { cited: 1, named: 0, of: 3 } }));
  assert.equal(v.total, 'Cited in 1 of 5 answers');
  assert.equal(v.more, 'Named without a link to your site in 1');
  assert.equal(v.byName, 'Found by name in 1 of 3 answers, 2 to check');
  assert.equal(v.verdict.title, 'AI Mode and ChatGPT name you');
  assert.match(v.verdict.sub, /1 answer to check/);
  assert.match(v.unsure, /^1 answer is not certain\./);
  assert.deepEqual(v.cited, view(newer()).cited); // names have nothing to do with what is cited
  assert.deepEqual(v.questions[2].cells.map((c) => saidOf(c)[0]), ['Repeats your name', 'Repeats your address', 'Cited']);
});

test('an address that the question has already is to check, also in a question of the owner', () => {
  const v = view(withNames({ 'q1 aimode': { status: 'absent', repeats: 'address' } }, { names: [], total: { cited: 1, named: 0, of: 5 } }));
  assert.equal(v.more, '1 to check');
  assert.equal(saidOf(v.questions[0].cells[1])[0], 'Repeats your address');
});

test('nobody names you', () => {
  const none = older();
  none.answers = none.answers.map((c) => (c.question === 'q2' || c.status !== 'cited' ? c : { ...c, status: 'absent' }));
  assert.deepEqual(view({ ...none, total: { cited: 0, named: 0, of: 5 } }).verdict.said, ['No AI assistant names you.']);
});

test('the texts are asked for again once the names have changed', () => {
  assert.notEqual(view(withNames({})).version, view(withNames({}, { names: ['Cafe Lumo'] })).version);
  assert.equal(view(older()).version, view(newer()).version);
});

test('names are to be confirmed only where a server knows them, and for the same customers', () => {
  const suggested = { names: { names: ['Jan Voorbeeld'], confirmed: false } };
  assert.equal(view(older()).suggested, false);
  assert.equal(view(newer(), suggested).suggested, true);
  assert.equal(view(newer(), { names: { ...suggested.names, confirmed: true } }).suggested, false);
  assert.equal(view(newer(), { ...suggested, customers: { country: 'BE', language: 'en' } }).suggested, false);
});
