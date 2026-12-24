// The scripted Café Linde demo (NEXT_PUBLIC_ENGINE=mock): copy, plans, diffs and history from
// the prototype (reference/Dashboard.dc.html), verbatim.
import linde from './mock-icons/linde.svg';
import mohn from './mock-icons/mohn.svg';
import ruth from './mock-icons/ruth.svg';
import type { Card, Deployment, DiffSign, LogEntry, LogLevel, LogMeta, Option, Request, Step, StepType, WorkspaceState } from './types';

export type Kind = 'book' | 'dark' | 'hours' | 'other';
/** Parts of the café site a task changes; CafeSite draws each one. */
export type PatchKey = 'navBook' | 'heroBook' | 'dark' | 'hours' | 'hoursLink';
export type DiffKey = PatchKey;
/** Adjustments asked for in a revision ("bigger buttons", "call it Reserve…"). */
export type Tweak = { big?: true; reserve?: true; deepGreen?: true; lighter?: true; green?: true; brunch?: true };

export function seed(now: number): LogEntry[] {
  const b = now - 3 * 3600e3 - 150e3;
  const m = { reqLabel: 'Update Apfelstrudel price · v3', branch: 'draft/req-0' };
  const a1 = { ...m, task: 'Update Apfelstrudel price', file: 'index.html' };
  const L: LogEntry[] = [];
  const add = (sec: number, src: string, text: string, extra?: LogMeta | null, lvl?: LogLevel) =>
    L.push({ id: L.length + 1, t: b + sec * 1000, src, text, lvl: lvl || 'info', ...m, ...(extra || {}) });
  L.push({ id: 1, t: b, group: true, text: 'Request · Strudel is €5.90 now, please update the menu' });
  add(0.1, 'pass', 'New request from Marie Huber · “Strudel is €5.90 now, please update the menu”');
  add(0.9, 'pass', 'Reading cafe-linde.at · index.html, styles.css');
  add(1.6, 'pass', 'Split into 1 task · branch draft/req-0');
  add(1.7, 'pass', 'agent-1 ← Update Apfelstrudel price', a1);
  add(2.4, 'agent-1', 'Started · index.html on draft/req-0', a1);
  add(3.2, 'agent-1', 'Read index.html · 148 lines', a1);
  add(4.0, 'agent-1', 'Found “Apfelstrudel” at line 131', a1);
  add(4.8, 'agent-1', 'Edit index.html  +1 −1', a1);
  add(5.6, 'agent-1', 'Build ok · 0.3s', a1);
  add(6.1, 'agent-1', 'Done in 3.7s · 1 commit to draft/req-0', a1);
  add(6.4, 'build', 'Draft rebuilt · draft--cafe-linde.pass.app · 0.3s');
  add(6.9, 'checks', 'Accessibility AA · Mobile 390 px · Lighthouse 98');
  add(6.9, 'checks', 'hero.jpg has no width/height · layout shift 0.04', null, 'warn');
  add(7.2, 'pass', 'Draft ready · 1 change waiting for review');
  L.push({ id: L.length + 1, t: b + 140e3, group: true, text: 'Deploy v3' });
  add(140.1, 'deploy', 'Approved by Yan · promoting draft/req-0 to production');
  add(140.5, 'build', 'Production build · 3 files · 0.4s');
  add(141.0, 'deploy', 'Deployed v3 to cafe-linde.at');
  return L;
}

export function kind(text: string): Kind {
  return /book|table|reserv/i.test(text) ? 'book' : /dark|black|header/i.test(text) ? 'dark' : /hour|open|time/i.test(text) ? 'hours' : 'other';
}

export function understand(text: string): string[] {
  return {
    book: ['Marie wants guests to reserve a table from the site, not only by phone.', 'Guests look at the header and the first screen first, so the button goes in both places.', 'Keep the café’s green #2f5d46 and AA contrast.'],
    dark: ['Make the header a dark coffee tone and keep the rest of the page light.', 'Header text must stay readable, so contrast gets checked after the change.'],
    hours: ['Guests look for opening hours on the page and in the menu.', 'Add a block with the hours and link it from the header.'],
    other: ['Find where this belongs on cafe-linde.at and change only that part.', 'Build a draft and run the checks before anything goes live.'],
  }[kind(text)];
}

export function question(text: string): { q: string; sub: string; options: Option[] } | null {
  if (kind(text) !== 'book') return null;
  return {
    q: 'Where should “Book a table” take guests?', sub: 'The site has no booking page yet. Pick one, or type your own answer.',
    options: [
      { key: 'form', label: 'A booking form on the site', sub: 'Date, time and party size', href: '#book' },
      { key: 'mail', label: 'An email to the café', sub: 'Opens the guest’s mail app', href: 'mailto:hallo@cafe-linde.at' },
      { key: 'auto', label: 'You decide', sub: 'Pass picks the booking form', href: '#book' },
    ],
  };
}

export function suggest(text: string): string[] {
  return {
    book: ['Bigger buttons', 'Call it “Reserve a table”', 'Darker green'],
    dark: ['A bit lighter', 'Use the café’s green'],
    hours: ['Add Sunday brunch'],
    other: ['Make it more visible'],
  }[kind(text)];
}

export function tweakFor(text: string): Tweak {
  const t: Tweak = {};
  if (/bigger|larger|big/i.test(text)) t.big = true;
  if (/reserv/i.test(text)) t.reserve = true;
  if (/darker green|deeper green/i.test(text)) t.deepGreen = true;
  if (/lighter/i.test(text)) t.lighter = true;
  if (/green/i.test(text) && !t.deepGreen) t.green = true;
  if (/brunch/i.test(text)) t.brunch = true;
  return t;
}

export type PlanStep = { title: string; file: string; patch: PatchKey | null; diff: DiffKey | null; lines: Step[] };

export function plan(text: string): PlanStep[] {
  const S = (type: StepType, text: string): Step => ({ type, text });
  const k = kind(text);
  if (k === 'book') return [
    { title: 'Add “Book a table” to the header', file: 'index.html', patch: 'navBook', diff: 'navBook', lines: [S('read', 'Read index.html · 148 lines'), S('search', 'Found <nav id="nav"> at line 112'), S('edit', 'Edit index.html  +1'), S('check', 'Contrast 7.4:1 · passes AA'), S('run', 'Build ok · 0.3s')] },
    { title: 'Add a booking button to the hero', file: 'index.html', patch: 'heroBook', diff: 'heroBook', lines: [S('search', 'Found #hero-actions at line 141'), S('edit', 'Edit index.html  +1'), S('warn', 'Buttons wrap below 360 px · added flex-wrap'), S('run', 'Build ok · 0.2s')] },
  ];
  if (k === 'dark') return [
    { title: 'Switch the header to a dark theme', file: 'styles.css', patch: 'dark', diff: 'dark', lines: [S('read', 'Read styles.css · header tokens'), S('edit', 'Edit styles.css  +2 −2'), S('run', 'Build ok · 0.2s')] },
    { title: 'Check contrast in the header', file: 'styles.css', patch: 'dark', diff: null, lines: [S('check', 'Nav links 7.9:1 · passes AA'), S('check', 'Logo 14.2:1 · passes AAA')] },
  ];
  if (k === 'hours') return [
    { title: 'Add an opening hours block', file: 'index.html', patch: 'hours', diff: 'hours', lines: [S('read', 'Read index.html · 148 lines'), S('edit', 'Edit index.html  +5'), S('run', 'Build ok · 0.3s')] },
    { title: 'Link “Hours” in the menu', file: 'index.html', patch: 'hoursLink', diff: 'hoursLink', lines: [S('edit', 'Edit index.html  +1'), S('run', 'Build ok · 0.2s')] },
  ];
  return [{ title: text.length > 48 ? text.slice(0, 46) + '…' : text, file: 'index.html', patch: null, diff: null, lines: [S('read', 'Read index.html · 148 lines'), S('search', 'Find the right section'), S('run', 'Build ok · 0.3s')] }];
}

export type Diff = [file: string, stats: string, lines: [DiffSign, string][]];

export function diffs(T: Tweak, href: string, bookLabel: string, sunday: string): Record<DiffKey, Diff> {
  return {
    navBook: ['index.html', '+1', [[' ', '<nav id="nav">'], [' ', '  <a href="#menu">Menu</a>'], [' ', '  <a href="#contact">Contact</a>'], ['+', '  <a class="nav-cta' + (T.big ? ' btn-lg' : '') + '" href="' + href + '">' + bookLabel + '</a>'], [' ', '</nav>']]],
    heroBook: ['index.html', '+2 −1', [['-', '<div id="hero-actions">'], ['+', '<div id="hero-actions" style="flex-wrap: wrap">'], ['+', '  <a class="btn btn-primary' + (T.big ? ' btn-lg' : '') + '" href="' + href + '">' + bookLabel + '</a>'], [' ', '  <a class="btn" href="#menu">See the menu</a>'], [' ', '</div>']]],
    dark: ['styles.css', '+2 −2', [[' ', '#site-header {'], ['-', '  --header-bg: #fdfbf7;'], ['+', '  --header-bg: #1f1b16;'], ['-', '  --header-fg: #1f1b16;'], ['+', '  --header-fg: #efe9de;'], [' ', '}']]],
    hours: ['index.html', '+5', [['+', '<section id="hours">'], ['+', '  <h2>Opening hours</h2>'], ['+', '  <p>Mon–Fri 7:30–19:00</p>'], ['+', '  <p>Sat 8:00–19:00 · Sun ' + sunday + '</p>'], ['+', '</section>'], [' ', '<section id="contact">']]],
    hoursLink: ['index.html', '+1', [[' ', '  <a href="#menu">Menu</a>'], ['+', '  <a href="#hours">Hours</a>'], [' ', '  <a href="#contact">Contact</a>']]],
  };
}


// ---- history before the first request ----
export function initialDeployments(now: number): Deployment[] {
  return [
    { v: 3, title: 'Update Apfelstrudel price', who: 'Yan', at: now - 3 * 3600e3 - 9e3 },
    { v: 2, title: 'Replace the hero photo', who: 'Yan', at: now - 26 * 3600e3 },
    { v: 1, title: 'First version of the site', who: 'Yan', at: now - 14 * 24 * 3600e3 },
  ];
}

export const PAST_REQUESTS: Request[] = initialDeployments(0).map((d, i) => ({ id: -1 - i, text: d.title }));

export const MOCK_SITES = [
  { id: 'site-1', name: 'Café Linde', initial: 'C', icon: linde.src as string, active: true },
  { id: 'site-2', name: 'Studio Mohn', initial: 'S', icon: mohn.src as string, active: false },
  { id: 'site-3', name: 'Bäckerei Ruth', initial: 'B', icon: ruth.src as string, active: false },
];

/** Check results on a ready draft. */
export const CHECK_RESULTS: [name: string, detail: string][] = [['Build', '0.3s'], ['Accessibility', 'AA · 7.4:1'], ['Mobile layout', '390 px ok'], ['Performance', 'Lighthouse 98']];

/** Workspace state before the first request: three versions already live, their logs. */
export function mockSeed(now: number): Pick<WorkspaceState, 'version' | 'deployments' | 'history' | 'cards' | 'next' | 'logs' | 'lid' | 'checks'> {
  const deployments = initialDeployments(now);
  const logs = seed(now);
  const cards: Card[] = PAST_REQUESTS.map((r, i) => ({
    id: i + 1, title: r.text, file: 'index.html', status: 'live', agent: 'agent-1', log: [], queue: [], reqId: r.id, ver: deployments[i].v,
  }));
  const checks = CHECK_RESULTS.map(([name, detail]) => ({ name, detail, status: 'pass' as const }));
  return { version: deployments[0].v, deployments, history: PAST_REQUESTS, cards, next: cards.length + 1, logs, lid: logs.length, checks };
}
