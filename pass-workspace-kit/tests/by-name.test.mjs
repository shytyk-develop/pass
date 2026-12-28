// `npm test`. Whether the site is found by its name: Google is believed, if it was asked for the same customers.
import assert from 'node:assert/strict';
import { test } from 'node:test';
const { byName } = await import('../src/lib/view/by-name.ts');

const search = (changes) => ({ text: 'Who is Cafe?', query: 'Cafe', by_name: true, state: 'found', place: null, looked: 9, ...changes });
const google = (...searches) => ({ country: 'NL', language: 'en', searches });
const NL = { country: 'NL', language: 'en' };

test('Google was asked for the name', () => {
  const first = search({ place: { position: 1, url: 'https://cafe.example/' } });
  assert.equal(byName(google(search({ by_name: false }), first), NL), first);
  const none = search();
  assert.equal(byName(google(none), NL), none);
});

test('it was not, or nothing came of it, or it was for other customers', () => {
  const found = google(search());
  for (const [asked, r] of [[null, NL], [google(search({ by_name: false })), NL], [google(search({ state: 'failed' })), NL], [found, { ...NL, country: 'BE' }], [found, { ...NL, language: 'nl' }]]) {
    assert.equal(byName(asked, r), null);
  }
});
