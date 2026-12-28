// A full audit of a site with the owner's Claude: who does it, for whom, and what it takes. The rules are in backend/app/geo.
import type { ApiGeo, ApiGeoRun, Customers } from './engine/client';
import type { WorkspaceState } from './engine/types';
import { choiceOf, CLAUDE, type Choice } from './models';

/** What one audit may use: the arguments of `pass-limit` in backend/app/templates/pass-agent.yml. */
export const LIMITS = { searches: 15, pages: 25, minutes: 18 };
/** One question at Olostep, in credits: once in Google, and once at each assistant. The rules are in backend/app/geo/olostep.py. */
export const CREDITS = { google: 1, answer: 3, assistants: 3 };
export const MAX_QUESTIONS = 10;
export const MAX_QUESTION = 200, MAX_QUERY = 80;
export const MAX_NAMES = 5, MAX_NAME = 80;
export const MAX_MARKET = 300;
/** With fewer competitors than this the search has found little: ENOUGH_COMPETITORS in backend/app/geo/export.py. */
export const ENOUGH_COMPETITORS = 4;

export const auditing = (geo: ApiGeo | null) => geo?.run?.status === 'running';

/** When its last step came to an end; null while one has yet to. */
export function endOf(run: ApiGeoRun): number | null {
  if (run.status === 'running') return null;
  const ends = run.steps.flatMap((x) => (x.finished_at ? [Date.parse(x.finished_at)] : []));
  return ends.length ? Math.max(...ends) : null;
}
/** For so long after its end an audit is still told about in the chat, when the page is loaded again. */
const FRESH_MS = 3_600_000;
export const isFresh = (run: ApiGeoRun, now: number) => now - (endOf(run) ?? 0) < FRESH_MS;

/** The model of the chat, if it is one of Claude's. So far only Claude can do it. */
export const auditor = ({ choice, catalogue }: Pick<WorkspaceState, 'choice' | 'catalogue'>): Choice => (choice.provider === CLAUDE ? choice : choiceOf(catalogue, CLAUDE));

const COUNTRIES = 'AD AE AF AG AI AL AM AO AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW';
const LANGUAGES = 'ar bg bn ca cs cy da de el en es et eu fa fi fr ga gl he hi hr hu hy id is it ja ka kk ko lb lt lv mk ms mt nb nl nn pl pt ro ru sk sl sq sr sv th tr uk ur uz vi zh';
/** What a report can be written in: REPORT_LANGUAGES in backend/app/geo/claims.py. */
const REPORTS = 'en nl de fr es it pt pl uk ru';

const names = (type: 'region' | 'language') => {
  const known = new Intl.DisplayNames(['en'], { type });
  return (code: string) => { try { return known.of(code) ?? code; } catch { return code; } };
};
export const countryName = names('region');
export const languageName = names('language');

const listed = (codes: string, name: (code: string) => string) => codes.split(' ').map((code) => ({ code, name: name(code) })).sort((a, b) => a.name.localeCompare(b.name, 'en'));
type Listed = { code: string; name: string }[];
let lists: { countries: Listed; languages: Listed; reports: Listed } | undefined;
/** For the fields of the form, by name. Made once, when somebody first needs them. */
export const places = () => (lists ??= { countries: listed(COUNTRIES, countryName), languages: listed(LANGUAGES, languageName), reports: listed(REPORTS, languageName) });

/** What was typed and not sent, by site and by finding: a window that closes and a tab that changes do not take it away. */
export const typed = { customers: new Map<string, Customers>(), answers: new Map<string, string[]>(), questions: new Map<string, Typed[]>(), names: new Map<string, TypedName[]>() };
/** A question while it is changed. `key`: for the list on screen. No id: it is new. */
export type Typed = { key: number; id?: string; text: string; query: string };
export type TypedName = { key: number; text: string };

/** “Netherlands, Dutch · companies in the region”. */
export const describe = ({ country, language, market }: Omit<Customers, 'report_language'>) => [[country && countryName(country), language && languageName(language)].filter(Boolean).join(', '), market].filter(Boolean).join(' · ');
