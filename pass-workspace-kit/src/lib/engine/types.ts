import type { ActionStatus } from '../action';
import type { Catalogue, Choice } from '../models';
import type { ApiAgent, ApiDraft, ApiGeo, ApiSite, ApiStatus, ApiSummary } from './client';

export type StepType = 'read' | 'search' | 'edit' | 'check' | 'warn' | 'run';
/** What goes on between two real steps of a run: see view/activity.ts. */
export type Stage = 'queue' | 'setup' | 'work' | 'save' | 'deploy' | 'build';
export type Step = { type: StepType; text: string; /** When it was done. */ t?: number; /** The stage that begins with it. */ starts?: Stage };

export type CardStatus = 'todo' | 'working' | 'review' | 'live' | 'reverted' | 'stopped' | 'unchanged' | 'discarded';

/** `@` stands where lines are left out; its text is the number of the next line. */
export type DiffSign = ' ' | '+' | '-' | '@';
export type DiffHunk = { file: string; stats: string; lines: [DiffSign, string][]; /** The whole file is new, or was deleted. */ is?: 'new' | 'gone'; /** It decides how the site is built. */ build?: boolean };

export type Card = {
  id: number;
  title: string;
  file: string;
  status: CardStatus;
  agent: string;
  log: Step[];
  queue: Step[];
  reqId: number;
  ver?: number;
  diffHunk?: DiffHunk | null;
  /** Every changed file (api engine); diffHunk then sums them up for the draft card. */
  diffHunks?: DiffHunk[];
};

export type Range = { from: number | null; to: number | null; t0?: number; t1?: number | null; stopped?: true; /** Expected seconds of work. */ pace?: number };

export type Option = { key: string; label: string; sub: string; href?: string };

export type PersonMessage = { kind: 'person'; who: string; initials: string; avatar?: string | null; text: string };
export type ThinkMessage = { kind: 'think'; reqId: number; done: boolean; lines: string[]; shown: number; dur?: number };
export type AskMessage = { kind: 'ask'; reqId: number; q: string; sub: string; options: Option[]; answer: string | null };
export type PlanMessage = { kind: 'plan'; reqId: number; text: string; range: Record<number, Range>; revision?: boolean; /** The run on GitHub. */ href?: string; /** The model that works on it, when it is known. */ by?: string };
export type ResultMessage = {
  kind: 'result';
  reqId: number;
  planId: number;
  revision: boolean;
  dur: number;
  warns: string[];
  shipped: number | null;
  chips?: string[];
  checkLabel?: string;
  checkDetail?: string;
  /** The model that made this draft, when it is known. */
  by?: string;
};
/** What a message offers to do next: see ui.act. */
export type Action = 'versions' | 'edit' | 'update' | 'restore' | 'recheck' | 'again';
export type TextMessage = { kind: 'text'; text: string; chips?: string[]; actions?: Action[]; /** The run on GitHub that this is about. */ href?: string };
export type DeployMessage = { kind: 'deploy'; text: string; status: 'Deployed'; ver: string; detail: string; who?: string };

export type MessageBody = PersonMessage | ThinkMessage | AskMessage | PlanMessage | ResultMessage | TextMessage | DeployMessage;
export type Message = { id: number; t: number } & MessageBody;
export type MessageOf<K extends MessageBody['kind']> = Message & Extract<MessageBody, { kind: K }>;

export type LogLevel = 'info' | 'warn' | 'error';
export type LogMeta = { reqLabel?: string; branch?: string; task?: string; file?: string };
export type LogGroup = { id: number; t: number; group: true; text: string };
export type LogLine = { id: number; t: number; group?: false; src: string; text: string; lvl: LogLevel } & LogMeta;
export type LogEntry = LogGroup | LogLine;

export type Deployment = { v: number; /** The request it came from. */ id?: string; title: string; who: string; at: number; /** Where the hosting keeps it. */ url?: string; /** The demo: it has the files of that version. */ same?: number };
/** A version to go back to. 0 is the site as it was before Pass. */
export type Target = { v: number; /** Its request. */ id: string | null };

export type Request = { id: number; text: string };
export type Toast = { text: string; tag: number };

export type Mode = 'live' | 'draft';
/** The windows of the bar under the preview. */
export type Panel = 'agent' | 'changes' | 'preview' | 'deploys' | 'logs' | 'geo';
export type LogSrc = 'all' | 'pass' | 'agents' | 'build' | 'deploy' | (string & {}); // or one agent

export type CheckStatus = 'idle' | 'run' | 'wait' | 'pass' | 'fail';
export type CheckItem = { name: string; detail: string; status: CheckStatus };

export type PlanTaskInput = {
  title: string;
  file: string;
  agent: string;
  queue?: Step[];
  diffHunk?: DiffHunk | null;
};

export type EngineEvent =
  | { type: 'think.progress'; lines: string[] }
  | { type: 'think.done'; lines?: string[] }
  | { type: 'ask'; q: string; sub: string; options: Option[] }
  | { type: 'plan'; text: string; revision?: boolean; tasks: PlanTaskInput[]; by?: string }
  /** Where the latest plan is carried out. */
  | { type: 'plan.link'; href: string }
  | { type: 'task.start'; cardId: number; pace?: number }
  | { type: 'task.step'; cardId: number; step: Step }
  | { type: 'task.done'; cardId: number }
  | { type: 'draft.ready'; warns?: string[]; previewUrl?: string | null; chips?: string[]; checkLabel?: string; checkDetail?: string; by?: string }
  | { type: 'log'; src: string; text: string; lvl?: LogLevel; meta?: LogMeta }
  | { type: 'log.group'; text: string }
  | { type: 'checks'; items: CheckItem[] }
  | { type: 'preview'; previewUrl?: string | null; prodUrl?: string | null }
  /** An approved draft is on its way to production. */
  | { type: 'ship.start' }
  /** It did not get there; the draft stays up for another approval. `text` is shown in the chat. */
  | { type: 'ship.failed'; text: string; actions?: Action[] }
  /** The site goes back to a version: published like a draft, but no agent has a part in it. */
  | { type: 'restore.start'; text: string; name: string }
  | { type: 'restore.failed'; text: string; actions: Action[] }
  | { type: 'deployed'; v: number; title?: string; who?: string }
  /** The agents could not finish; `text` is the reason shown in the chat. `keepDraft`: it was a change
   *  to a draft, and the draft from before it stays up for review. */
  | { type: 'failed'; text: string; href?: string; keepDraft?: boolean; actions?: Action[] }
  /** Stopped by the user. */
  | { type: 'stopped'; href?: string; keepDraft?: boolean }
  /** The agent is done and has changed nothing. */
  | { type: 'unchanged'; href?: string; keepDraft?: boolean; actions: Action[] }
  | { type: 'note'; text: string };

export type WorkspaceState = {
  draft: string;
  version: number;
  next: number;
  reqId: number;
  request: Request | null;
  splitting: boolean;
  shipping: boolean;
  /** The same for the Approve buttons: the result stays on them for a moment. */
  ship: ActionStatus;
  ready: boolean;
  awaiting: number | null;
  stopped: boolean;
  mode: Mode;
  /** The open window; null while there is only the bar. */
  panel: Panel | null;
  open: Record<string, boolean>;
  toast: Toast | null;
  history: Request[];
  navQ: string;
  /** The Logs window shows everything there is, not only the open request. */
  logAll: boolean;
  logSrc: LogSrc;
  logQ: string;
  logWarn: boolean;
  logOpen: number | null;
  deployments: Deployment[];
  cards: Card[];
  messages: Message[];
  logs: LogEntry[];
  checks: CheckItem[];
  previewUrl: string | null;
  prodUrl: string | null;
  siteHost: string;
  now: number;
  mc: number;
  lid: number;
  /** Name of the site on screen; siteHost is its address. Empty while no site is connected. */
  siteName: string;

  // The rest is filled by the api engine only.
  sites: ApiSite[];
  siteId: string | null;
  /** The site's history as the backend keeps it, newest first. */
  requests: ApiSummary[];
  /** The request on screen; null for a new one. */
  openId: string | null;
  load: 'loading' | 'ready' | { error: string };
  /** Another site takes the place of one that was removed, or a new one was added: its shape is shown for a moment. */
  turning: boolean;
  /** Every provider and model there is; null in the demo and until it has come. */
  catalogue: Catalogue | null;
  /** The model for the next message and how hard it thinks, remembered for each site. */
  choice: Choice;
  /** The provider that works on the request on screen, or did last. */
  worker: string;
  /** The backend's status of the request on screen. */
  phase: ApiStatus | null;
  /** The agents in the site's GitHub Actions; null until the backend has looked. */
  agent: ApiAgent | null;
  agentError: string;
  /** How AI search reads the live site; null until the backend has said. */
  geo: ApiGeo | null;
  geoError: string;
  /** Findings that are ticked in the GEO window. null: nobody has chosen, so all that are ready are. */
  geoPicked: string[] | null;
  /** The audit that the chat tells about, by its id. */
  auditShown: string | null;
  /** The findings that the request on screen is to fix. Doing it again takes them again. */
  fixing: string[];
  /** The provider whose key the Agent window asks for. Empty: none; null: the one that needs it. */
  keyFor: string | null;
  /** Messages up to this id were there when the conversation was opened. Only later ones come in with motion. */
  still: number;
  /** The site the pointer is on: its page is loaded ahead. */
  warm: string | null;
  /** How often each site went live since this page was loaded: its live preview is then loaded again. */
  reloads: Record<string, number>;
  /** A request was not sent because the agent is not set up: offer to do that. */
  offerAgent: boolean;
  /** Whether the draft in review still goes with the site; null while nobody has looked. */
  fit: ApiDraft | null;
  /** Approve was pressed for a draft that was made from an earlier site: is that all right? */
  sure: boolean;
  /** The request on screen goes back to this version. `error`: why it did not. */
  restore: { name: string; error?: string } | null;
  /** The version that the “Go back” window asks about. */
  target: Target | null;
  /** The “Add site” window is open. */
  adding: boolean;
  /** The site that the “Remove site” window asks about. */
  removing: ApiSite | null;
};

export interface Engine {
  submit(text: string): void;
  answer(opt: Option | string): void;
  revise(text: string): void;
  /** `sure`: also when the site has changed since the preview. */
  approve(sure?: boolean): void;
  stop(): void;
  newSession(): void;
  rollback(v: number): void;
  ingest(event: EngineEvent): void;
  /** The demo after a page reload: end what was cut off. */
  resume(): void;
  dispose(): void;
}
