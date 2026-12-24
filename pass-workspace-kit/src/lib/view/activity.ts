// What the chat shows between two things that Pass knows for sure.
// GitHub reports only a few stages of a run (see Stage), minutes apart. The lines here fill the time in between: they
// say what usually goes on at that stage, in general words. They must never name a file, a number or a result (“tests
// passed”), because nobody has checked that. When the next real step arrives, they make way for it, so a finished task
// keeps the real steps only. They are not in Logs either.
// Everything is worked out from the seed and the time: after a reload the same request goes on with the same lines.
import { isScripted, whoOf } from '../engine/data';
import type { Card, MessageOf, Stage, StepType, WorkspaceState } from '../engine/types';
import type { StepVM } from './thread';

type Line = readonly [StepType, string];
type Topic = { words: RegExp; look: Line[]; make: Line[] };

export type Span = { stage: Stage; from: number; to: number | null };
export type Track = { seed: string; text: string; /** The agent: “Codex”. */ who: string; /** Expected seconds of its work. */ pace: number; spans: Span[]; running: boolean };
export type Row = StepVM & { key: string; gone: boolean };

/** Finished lines that stay above the running one. */
const KEPT = 3;
/** Without news from GitHub for this long, the machine is taken to be ready. */
const SETUP_SECONDS = 20;

/** Stands for the agent's name in a line. */
const NAME = '{agent}';
const named = (text: string, who: string) => text.replace(NAME, who);

// --- The lines ----------------------------------------------------------------------------

/** One line from each group, in this order; then `wait`, for as long as it takes. */
const STAGES: Record<Exclude<Stage, 'work'>, { first: Line[][]; wait: Line[] }> = {
  queue: {
    first: [
      [['run', 'Handing the task to GitHub'], ['run', 'Sending the task to GitHub Actions'], ['run', 'Asking GitHub for a machine']],
      [['run', 'Waiting for a free machine'], ['run', 'Waiting for GitHub to start'], ['run', 'Waiting in GitHub’s queue']],
    ],
    wait: [['run', 'Still in the queue on GitHub'], ['run', 'GitHub is finding a machine'], ['run', 'Waiting for the run to start'], ['run', 'Checking the queue again']],
  },
  setup: {
    first: [
      [['run', 'Starting a clean machine'], ['run', 'Setting up a workspace'], ['run', 'Preparing a fresh environment']],
      [['read', 'Downloading the project'], ['read', 'Getting the draft branch'], ['read', 'Copying the repository']],
      [['run', 'Getting the tools ready'], ['run', 'Getting {agent} ready'], ['run', 'Finishing the setup']],
    ],
    wait: [],
  },
  save: {
    first: [
      [['edit', 'Collecting the changes'], ['edit', 'Gathering the edits'], ['edit', 'Putting the changes together']],
      [['search', 'Looking for secrets before saving'], ['search', 'Making sure no keys slip in']],
      [['run', 'Making a commit'], ['run', 'Saving to the draft branch'], ['run', 'Sending the commit to GitHub']],
    ],
    wait: [['run', 'Waiting for GitHub to confirm'], ['run', 'Waiting for the run to close'], ['run', 'Asking GitHub about the commit']],
  },
  deploy: {
    first: [
      [['run', 'Waiting for the hosting to notice'], ['run', 'Waiting for the hosting to pick it up'], ['run', 'Letting the hosting know']],
      [['search', 'Looking for the new deployment'], ['search', 'Asking GitHub about the deployment'], ['search', 'Watching for a deployment']],
    ],
    wait: [['run', 'Still waiting for the hosting'], ['search', 'Checking for the deployment again'], ['run', 'The hosting is taking its time'], ['run', 'Waiting for an answer from the hosting']],
  },
  build: {
    first: [
      [['run', 'The hosting is building the site'], ['run', 'Building the draft version'], ['run', 'Building the preview']],
      [['run', 'Waiting for the build'], ['run', 'Letting the build run'], ['run', 'Following the build']],
      [['search', 'Asking if the preview is up'], ['search', 'Checking on the deployment'], ['search', 'Waiting for the preview’s address']],
    ],
    wait: [['run', 'The build is still running'], ['search', 'Checking on the build again'], ['run', 'Waiting for the hosting to finish'], ['run', 'Almost there, waiting for the build'], ['search', 'Asking for the preview once more']],
  },
};

const START: Line[] = [['read', 'Reading the request'], ['read', 'Going through the task'], ['read', 'Taking in the request'], ['run', 'Handing the request to {agent}'], ['read', 'Working out what is being asked']];

const LOOK: Line[] = [
  ['search', 'Analyzing the project'], ['read', 'Looking around the project'], ['search', 'Finding where to start'], ['read', 'Learning how the site is built'],
  ['search', 'Mapping out the pages'], ['read', 'Reading the code around it'], ['search', 'Tracing how the parts connect'], ['read', 'Getting to know the structure'],
  ['search', 'Looking for the right place'], ['read', 'Picking up the project’s style'], ['search', 'Searching for related code'], ['read', 'Studying the components'],
  ['search', 'Seeing what is already there'], ['read', 'Following the page from top to bottom'], ['search', 'Narrowing down what matters'], ['read', 'Reading up on the details'],
];
const PLAN: Line[] = [
  ['run', 'Planning the change'], ['run', 'Weighing the options'], ['run', 'Choosing the simplest way'], ['run', 'Breaking the task into parts'],
  ['run', 'Thinking through the details'], ['run', 'Deciding what to touch'], ['run', 'Sketching the solution'], ['run', 'Working out the order of steps'],
  ['run', 'Thinking about side effects'], ['run', 'Settling on an approach'],
];
const MAKE: Line[] = [
  ['edit', 'Making the change'], ['edit', 'Writing the code'], ['edit', 'Working on the main part'], ['edit', 'Putting the pieces in place'],
  ['edit', 'Shaping the details'], ['edit', 'Fitting it into the project'], ['edit', 'Connecting the parts'], ['edit', 'Filling in what is missing'],
  ['edit', 'Refining the change'], ['edit', 'Keeping to the project’s style'], ['edit', 'Building it step by step'], ['edit', 'Working through the edits'],
  ['edit', 'Adjusting the code around it'], ['edit', 'Moving on to the next part'],
];
const REVIEW: Line[] = [
  ['read', 'Going over the change'], ['read', 'Rereading the request'], ['search', 'Looking for loose ends'], ['read', 'Comparing with the request'],
  ['edit', 'Tidying up'], ['edit', 'Polishing the details'], ['read', 'Reading it through once more'], ['search', 'Looking for anything left over'],
  ['edit', 'Smoothing out the rough edges'], ['run', 'Wrapping up'], ['edit', 'Adding the finishing touches'],
];
/** It takes longer than usual. */
const LONGER: Line[] = [
  ['run', 'This one takes a little longer'], ['run', 'Still on it'], ['edit', 'Working on the harder part'], ['read', 'Going back over the code'],
  ['run', 'Thinking it through again'], ['edit', 'Making another pass'], ['search', 'Digging deeper'], ['run', 'Taking the time to do it well'],
  ['edit', 'Reworking a part of it'], ['read', 'Taking a second look'], ['run', 'Bigger changes need more time'], ['search', 'Following one more lead'],
  ['edit', 'Carrying on with the edits'], ['run', '{agent} is still working'], ['read', 'Rereading a tricky spot'], ['edit', 'Bringing it all together'],
];

// Words are looked for in English and Russian. `\b` does not work next to Cyrillic letters.
const TOPICS: Topic[] = [
  {
    words: /colou?r|\bdark|\blight|theme|palette|gradient|цвет|т[её]мн|светл|\bтем[аыу]|градиент|фон/i,
    look: [['search', 'Finding where the colors live'], ['read', 'Studying the palette']],
    make: [['edit', 'Working on the colors'], ['edit', 'Matching the shades'], ['edit', 'Tuning the palette']],
  },
  {
    words: /\btext|title|heading|\bcopy\b|wording|translat|font|текст|заголов|надпис|слов|перев|шрифт|опечат/i,
    look: [['search', 'Finding the text'], ['read', 'Reading the wording on the page']],
    make: [['edit', 'Working on the wording'], ['edit', 'Placing the text'], ['edit', 'Choosing the words']],
  },
  {
    words: /button|\bcta\b|\blink|кнопк|ссылк/i,
    look: [['search', 'Finding the buttons'], ['read', 'Seeing how buttons are made here']],
    make: [['edit', 'Working on the button'], ['edit', 'Giving the button its look']],
  },
  {
    words: /image|photo|picture|\bicon|logo|gallery|video|картин|фото|изображ|иконк|логотип|галере|видео/i,
    look: [['search', 'Finding the images'], ['read', 'Seeing how images are placed']],
    make: [['edit', 'Working on the visuals'], ['edit', 'Placing the visuals']],
  },
  {
    words: /layout|spacing|align|cent(er|re)|margin|padding|grid|column|bigger|smaller|size|отступ|выровн|центр|сетк|колон|размер|больше|меньше|крупнее|располож/i,
    look: [['search', 'Looking at the layout'], ['read', 'Studying the spacing']],
    make: [['edit', 'Working on the layout'], ['edit', 'Adjusting the spacing'], ['edit', 'Lining things up']],
  },
  {
    words: /mobile|phone|responsive|tablet|small screen|мобильн|телефон|адаптив|планшет/i,
    look: [['search', 'Looking at the small screens'], ['read', 'Looking at the phone version']],
    make: [['edit', 'Working on the mobile version'], ['edit', 'Fitting it to small screens']],
  },
  {
    words: /\bform|input|field|contact|sign ?up|log ?in|subscri|форм[ауые]|\bпол[ея]|контакт|регистрац|вход|подписк/i,
    look: [['search', 'Finding the form'], ['read', 'Following how the form works']],
    make: [['edit', 'Working on the form'], ['edit', 'Arranging the fields']],
  },
  {
    words: /menu|\bnav|header|footer|sidebar|меню|навигац|шапк|подвал|футер|хедер/i,
    look: [['search', 'Finding the navigation'], ['read', 'Seeing how pages are linked']],
    make: [['edit', 'Working on the navigation'], ['edit', 'Putting the menu in order']],
  },
  {
    words: /animat|motion|transition|hover|smooth|анимац|плавн|движен|наведен/i,
    look: [['search', 'Looking at how things move'], ['read', 'Studying the existing motion']],
    make: [['edit', 'Working on the motion'], ['edit', 'Tuning the timing'], ['edit', 'Smoothing the movement']],
  },
  {
    words: /\bfix|\bbug|broken|error|doesn.t work|not working|исправ|почин|ошибк|\bбаг|слома|не работает/i,
    look: [['search', 'Looking for the cause'], ['read', 'Following the problem back'], ['search', 'Narrowing down the problem']],
    make: [['edit', 'Working on the fix'], ['edit', 'Dealing with the cause']],
  },
  {
    words: /\bpage\b|section|\bblock|landing|pricing|\bfaq|about|страниц|секци|раздел|блок|лендинг|цен[ыа]/i,
    look: [['search', 'Finding a place for the section'], ['read', 'Seeing how sections are built']],
    make: [['edit', 'Working on the section'], ['edit', 'Laying out the content'], ['edit', 'Giving the section its shape']],
  },
  {
    words: /remove|delete|hide|clean|удал|убер|убра|скры|очист/i,
    look: [['search', 'Finding what has to go'], ['search', 'Seeing what depends on it']],
    make: [['edit', 'Taking out what is not needed'], ['edit', 'Closing the gap it leaves']],
  },
];

// --- Turning them into a sequence ---------------------------------------------------------

/** Random numbers from 0 to 1, the same for the same seed. */
function dice(seed: string): () => number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return () => {
    h = (h + 0x6d2b79f5) | 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffled<T>(list: readonly T[], roll: () => number): T[] {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(roll() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

type Timed = { line: Line; seconds: number };

/** Over and over, in a new order each time, never the same line twice in a row. */
function* forever(pool: Line[], roll: () => number, seconds: () => number): Generator<Timed> {
  let last: Line | undefined;
  while (true) {
    const round = shuffled(pool, roll);
    if (round[0] === last) round.push(round.shift() as Line);
    for (const line of round) { last = line; yield { line, seconds: seconds() }; }
  }
}

/** The agent's work: look, plan, make, go over it. Each part gets its share of the expected time. */
function* work(t: Track, roll: () => number): Generator<Timed> {
  const topics = shuffled(TOPICS.filter((x) => x.words.test(t.text)), roll).slice(0, 2);
  // What the request is about comes early among the general lines, but not always first.
  const mix = (pool: Line[], own: Line[]) => {
    const list = shuffled(pool, roll);
    shuffled(own, roll).slice(0, 3).forEach((line, i) => list.splice(i * 2 + Math.floor(roll() * 2), 0, line));
    return list;
  };
  const usual = Math.min(6, Math.max(3.5, t.pace / 18));
  const pause = () => usual * (0.65 + roll() * 0.8);
  yield { line: shuffled(START, roll)[0], seconds: 2.5 + roll() * 2 };
  const parts: [number, Line[]][] = [
    [0.3, mix(LOOK, topics.flatMap((x) => x.look))],
    [0.42, shuffled(PLAN, roll)],
    [0.8, mix(MAKE, topics.flatMap((x) => x.make))],
    [1, shuffled(REVIEW, roll)],
  ];
  let spent = 0;
  for (const [until, pool] of parts) {
    for (const line of pool) {
      const seconds = pause();
      yield { line, seconds };
      spent += seconds;
      if (spent >= t.pace * until) break;
    }
  }
  yield* forever(LONGER, roll, () => 6 + roll() * 5);
}

function* script(t: Track, stage: Stage, roll: () => number): Generator<Timed> {
  if (stage === 'work') { yield* work(t, roll); return; }
  const { first, wait } = STAGES[stage];
  for (const group of first) {
    yield { line: group[Math.floor(roll() * group.length)], seconds: stage === 'setup' ? SETUP_SECONDS / first.length : 3 + roll() * 2.5 };
  }
  // The checkout was not reported, so the agent has to be at work by now.
  if (stage === 'setup') yield* work(t, roll);
  else yield* forever(wait, roll, () => 5 + roll() * 4);
}

/** Lines of a stage that have begun by `at`; the last one is running. */
function begun(t: Track, index: number, at: number): Line[] {
  const { stage, from } = t.spans[index];
  const out: Line[] = [];
  let left = (at - from) / 1000;
  for (const { line, seconds } of script(t, stage, dice(t.seed + ':' + stage))) {
    out.push([line[0], named(line[1], t.who)]);
    left -= seconds;
    if (left < 0) break;
  }
  return out;
}

/** Whether the line that is running now is about changing the project: the ones with a pencil. */
export function changingAt(t: Track, now: number): boolean {
  const last = t.spans.length - 1;
  // Later on the pencil stands for collecting the changes, when the agent is done with them.
  return t.running && ['setup', 'work'].includes(t.spans[last].stage) && begun(t, last, now).pop()?.[0] === 'edit';
}

/** The task's steps with the lines of the running stage. Lines that have to go come along once more as `gone`. */
export function rowsAt(steps: StepVM[], t: Track | undefined, now: number): Row[] {
  const real = steps.map((s, i) => ({ ...s, key: 's' + i, gone: false }));
  if (!t) return real;
  const lines = (index: number, at: number, over: boolean): Row[] => {
    const all = begun(t, index, at);
    const end = all.length - 1;
    return all.map(([type, text], i) => {
      const running = i === end && !over;
      return {
        key: index + ':' + i, type, running, text: running ? text + '…' : text,
        color: running ? 'var(--text)' : 'var(--muted)', gone: over || i < end - KEPT,
      };
    }).slice(-KEPT - 3);
  };
  // A stage ends with the real step that starts the next one; the last stage ends with the last step.
  const last = t.spans.length - 1;
  const closed = t.running ? last - 1 : last;
  const before = steps.findIndex((s) => s.starts === t.spans[closed + 1]?.stage);
  const leaving = closed >= 0 && now - (t.spans[closed].to ?? 0) < 1500 ? lines(closed, t.spans[closed].to as number, true) : [];
  const at = before < 0 ? real.length : before;
  return [...real.slice(0, at), ...leaving, ...real.slice(at), ...(t.running ? lines(last, now, false) : [])];
}

// --- How far it is ------------------------------------------------------------------------

/** Where the bar is when a stage begins and ends, and how long the stage usually takes. */
const REACH: Record<Stage, [from: number, to: number, seconds: number]> = {
  queue: [3, 7, 12], setup: [7, 14, 14], work: [14, 74, 0], save: [74, 80, 10], deploy: [80, 86, 15], build: [86, 98, 40],
};

/** A guess, in percent. It always moves on, but slower and slower, and never gets to the end of a stage by itself. */
export function progressAt(stage: Stage, from: number, pace: number, now: number): number {
  let at: Stage = stage;
  let seconds = Math.max(0, (now - from) / 1000);
  if (stage === 'setup' && seconds > SETUP_SECONDS) { at = 'work'; seconds -= SETUP_SECONDS; }
  const [low, high, usual] = REACH[at];
  return low + (high - low) * (1 - Math.exp((-1.6 * seconds) / (usual || pace)));
}

/** 0:34 */
export const elapsed = (t: Track, now: number) => {
  const s = Math.max(0, Math.floor((now - t.spans[0].from) / 1000));
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
};

/** The agent's task in a plan, stage by stage. Undefined: an agent whose steps say it all. */
export function trackOf(s: WorkspaceState, plan: MessageOf<'plan'>, card: Card): Track | undefined {
  const range = plan.range[card.id];
  if (isScripted(card.agent) || !range) return undefined;
  const spans: Span[] = [{ stage: 'queue', from: plan.t, to: null }];
  const next = (stage: Stage, from: number) => {
    spans[spans.length - 1].to = from;
    spans.push({ stage, from, to: null });
  };
  if (range.from != null) {
    next('setup', range.t0 ?? plan.t);
    for (const step of card.log.slice(range.from, range.to ?? undefined)) if (step.starts) next(step.starts, step.t ?? plan.t);
  }
  const running = !range.stopped && range.to == null && (card.status === 'todo' || card.status === 'working');
  if (!running) spans[spans.length - 1].to = range.t1 ?? plan.t;
  // Counted, because ids of messages are different after a reload.
  const nth = s.messages.filter((m) => m.kind === 'plan' && m.id < plan.id).length;
  return { seed: s.openId + ':' + nth, text: card.title, who: whoOf(card.agent), pace: range.pace ?? 90, spans, running };
}

/** The agent's task that is running now. */
export function runningTrack(s: WorkspaceState): Track | undefined {
  const plan = s.messages.filter((m) => m.kind === 'plan').pop();
  if (!plan) return undefined;
  return s.cards.filter((c) => c.id in plan.range).map((c) => trackOf(s, plan, c)).find((t) => t?.running);
}

/** What Pass does before the run exists, in the order it does it. */
const BEFORE: [seconds: number, text: string][] = [
  [0, 'Reading the request…'], [3, 'Preparing a draft branch…'], [7, 'Asking GitHub to start {agent}…'], [14, 'Waiting for GitHub to answer…'],
];
export const before = (who: string) => BEFORE.map(([, text]) => named(text, who));
/** Which of them it is by now. */
export const beforeRun = (since: number, now: number) => BEFORE.filter(([s]) => s * 1000 <= Math.max(0, now - since)).length - 1;
