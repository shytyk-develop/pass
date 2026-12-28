// What an audit has done, one line for each thing that has really happened, in the order of its steps. Nothing is
// counted ahead: a line is there once the backend has said so.
import type { ApiGeo, ApiGeoReview, ApiGeoStep } from '../engine/client';

/** The rows of the GEO window: the steps of an audit, and afterwards the parts of its report. */
export type RowId = 'site' | 'access' | 'questions' | 'competitors' | 'code' | 'fix' | 'answers';
/** Not `answers`: nobody waits for the AI assistants. They go on by themselves, and longer than the audit. */
export const ROWS: RowId[] = ['site', 'access', 'questions', 'competitors', 'code', 'fix'];

/** `at`: the page, check, question, competitor, file or finding that it is about, counted in its row. */
export type Act = { id: string; row: RowId; verb: 'Opened' | 'Checked' | 'Asked' | 'Compared' | 'Read' | 'Wrote'; text: string; at: number; /** Asked: the source, whom it has named, and whether the site is among them. */ source?: string; hosts?: string[]; named?: boolean };

/** An audit that has failed and can't be repeated any more is history. What it has given is still there. */
export const isPast = (geo: ApiGeo | null) => !!geo?.run && ['failed', 'stopped'].includes(geo.run.status) && !geo.run.can_retry;
export const current = (geo: ApiGeo | null): ApiGeo | null => (geo && isPast(geo) ? { ...geo, run: null } : geo);

export const stepOf = (geo: ApiGeo | null, id: ApiGeoStep['id']) => geo?.run?.steps.find((s) => s.id === id);
const ended = (step: ApiGeoStep | undefined) => !step || step.state === 'done';

/** The live site is being read for what is on screen. After a change went live it is also read by itself. */
export const isReading = (geo: ApiGeo) => geo.running && (!geo.run || ['waiting', 'running'].includes(stepOf(geo, 'checks')?.state ?? ''));

/** What belongs to the audit on screen. The rest may be there from an earlier one. */
export function ownOf(geo: ApiGeo) {
  const { run, scan, google } = geo;
  return {
    google: !!google && (!run || (stepOf(geo, 'google')?.state === 'done' && Date.parse(google.made_at) >= Date.parse(run.created_at))),
    scan: !!scan && (!run || (stepOf(geo, 'checks')?.state !== 'waiting' && Date.parse(scan.checked_at) >= Date.parse(run.created_at))),
    research: !!geo.research && ended(stepOf(geo, 'research')),
    review: !!geo.review && ended(stepOf(geo, 'review')),
  };
}

/** The files that the findings are in, each with how many. Only those that are there: some have yet to be made. */
export function filesOf(review: ApiGeoReview): { file: string; url: string; findings: number }[] {
  const files = new Map<string, { url: string; ids: Set<string> }>();
  for (const f of review.findings) {
    for (const { file, url } of f.places) {
      if (!file || !url) continue;
      const known = files.get(file) ?? { url, ids: new Set() };
      known.ids.add(f.id);
      files.set(file, known);
    }
  }
  return [...files].map(([file, { url, ids }]) => ({ file, url, findings: ids.size }));
}

/** An address without what is the same in all of them: “bean.example/lunch”. */
export function short(url: string): string {
  try {
    const at = new URL(url);
    return (hostOf(url) + readable(at.pathname) + at.search).replace(/\/$/, '');
  } catch { return url; }
}
export function hostOf(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; }
}
/** “%C3%A9” as “é”. Not with signs that nobody sees: some of them turn the text around, and the address would seem another one. */
export function readable(path: string): string {
  try {
    const said = decodeURI(path);
    return /[\p{Cf}\p{Cc}]/u.test(said) ? path : said;
  } catch { return path; }
}

/** `nameOf`: of a source. `checkOf`: what a check is about. */
export function actsOf(geo: ApiGeo | null, nameOf: (source: string) => string, checkOf: (check: string) => string): Act[] {
  if (!geo) return [];
  const own = ownOf(geo);
  const { scan, research, review } = geo;
  const acts: Act[] = [];
  const reading = isReading(geo);
  const opened = reading ? geo.opening : own.scan && scan ? scan.opened : [];
  opened.forEach((url, at) => acts.push({ id: 'open ' + url, row: 'site', verb: 'Opened', text: short(url), at }));
  if (!reading && own.scan && scan) scan.checks.forEach((c, at) => acts.push({ id: 'check ' + c.check, row: 'access', verb: 'Checked', text: checkOf(c.check), at }));
  if (!geo.run) return acts;
  if (own.research && research) {
    research.questions.forEach((q, at) => q.answers.forEach(({ source, urls, status }) => acts.push({ id: 'ask ' + at + ' ' + source, row: 'questions', verb: 'Asked', text: nameOf(source) + ' · ' + q.searches.join(', '), at, source, hosts: urls.map(hostOf), named: status === 'named' })));
    research.competitors.forEach((c, at) => acts.push({ id: 'compare ' + c.url, row: 'competitors', verb: 'Compared', text: short(c.url), at, hosts: [hostOf(c.url)] }));
  }
  if (own.review && review) {
    filesOf(review).forEach(({ file }, at) => acts.push({ id: 'read ' + file, row: 'code', verb: 'Read', text: file, at }));
    review.findings.forEach((f, at) => acts.push({ id: 'write ' + f.id, row: 'fix', verb: 'Wrote', text: f.title, at }));
  }
  return acts;
}
