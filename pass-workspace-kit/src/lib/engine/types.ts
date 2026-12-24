import type { ClaudeModel } from '../models';
import type { ApiAgent, ApiSite, ApiStatus, ApiSummary } from './client';

export type StepType = 'read' | 'search' | 'edit' | 'check' | 'warn' | 'run';
export type Step = { type: StepType; text: string };

export type CardStatus = 'todo' | 'working' | 'review' | 'live' | 'reverted' | 'stopped' | 'discarded';

export type DiffSign = ' ' | '+' | '-';
export type DiffHunk = { file: string; stats: string; lines: [DiffSign, string][] };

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

export type Range = { from: number | null; to: number | null; t0?: number; t1?: number | null; stopped?: true };

export type Option = { key: string; label: string; sub: string; href?: string };

export type PersonMessage = { kind: 'person'; who: string; initials: string; avatar?: string | null; text: string };
export type ThinkMessage = { kind: 'think'; reqId: number; done: boolean; lines: string[]; shown: number; dur?: number };
export type AskMessage = { kind: 'ask'; reqId: number; q: string; sub: string; options: Option[]; answer: string | null };
export type PlanMessage = { kind: 'plan'; reqId: number; text: string; range: Record<number, Range>; revision?: boolean; /** The run on GitHub. */ href?: string };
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
  /** The Claude that made this draft, when it is known. */
  model?: ClaudeModel;
};
export type TextMessage = { kind: 'text'; text: string; chips?: string[]; /** The run on GitHub that this is about. */ href?: string };
export type DeployMessage = { kind: 'deploy'; text: string; status: 'Deployed'; ver: string; detail: string; who?: string };

export type MessageBody = PersonMessage | ThinkMessage | AskMessage | PlanMessage | ResultMessage | TextMessage | DeployMessage;
export type Message = { id: number; t: number } & MessageBody;
export type MessageOf<K extends MessageBody['kind']> = Message & Extract<MessageBody, { kind: K }>;

export type LogLevel = 'info' | 'warn' | 'error';
export type LogMeta = { reqLabel?: string; branch?: string; task?: string; file?: string };
export type LogGroup = { id: number; t: number; group: true; text: string };
export type LogLine = { id: number; t: number; group?: false; src: string; text: string; lvl: LogLevel } & LogMeta;
export type LogEntry = LogGroup | LogLine;

export type Deployment = { v: number; title: string; who: string; at: number; rollback?: boolean };

export type Request = { id: number; text: string };
export type Toast = { text: string; tag: number };

export type Mode = 'live' | 'draft';
export type Tab = 'preview' | 'changes' | 'logs';
export type LogSrc = 'all' | 'pass' | 'agents' | 'build' | 'deploy' | 'claude' | `agent-${number}`;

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
  | { type: 'plan'; text: string; revision?: boolean; tasks: PlanTaskInput[] }
  /** Where the latest plan is carried out. */
  | { type: 'plan.link'; href: string }
  | { type: 'task.start'; cardId: number }
  | { type: 'task.step'; cardId: number; step: Step }
  | { type: 'task.done'; cardId: number }
  | { type: 'draft.ready'; warns?: string[]; previewUrl?: string | null; chips?: string[]; checkLabel?: string; checkDetail?: string; model?: ClaudeModel }
  | { type: 'log'; src: string; text: string; lvl?: LogLevel; meta?: LogMeta }
  | { type: 'log.group'; text: string }
  | { type: 'checks'; items: CheckItem[] }
  | { type: 'preview'; previewUrl?: string | null; prodUrl?: string | null }
  /** An approved draft is on its way to production. */
  | { type: 'ship.start' }
  /** It did not get there; the draft stays up for another approval. `text` is shown in the chat. */
  | { type: 'ship.failed'; text: string }
  | { type: 'deployed'; v: number; title?: string; who?: string }
  /** The agents could not finish; `text` is the reason shown in the chat. `keepDraft`: it was a change
   *  to a draft, and the draft from before it stays up for review. */
  | { type: 'failed'; text: string; href?: string; keepDraft?: boolean }
  /** Stopped by the user. */
  | { type: 'stopped'; href?: string; keepDraft?: boolean }
  | { type: 'note'; text: string };

export type WorkspaceState = {
  draft: string;
  version: number;
  next: number;
  reqId: number;
  request: Request | null;
  splitting: boolean;
  shipping: boolean;
  ready: boolean;
  awaiting: number | null;
  stopped: boolean;
  mode: Mode;
  tab: Tab;
  open: Record<string, boolean>;
  toast: Toast | null;
  asking: boolean;
  history: Request[];
  navQ: string;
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
  /** The Claude for the next message, remembered for each site. */
  model: ClaudeModel;
  /** The backend's status of the request on screen. */
  phase: ApiStatus | null;
  /** Claude in the site's GitHub Actions; null until the backend has looked. */
  agent: ApiAgent | null;
  agentError: string;
  /** A request was not sent because Claude is not set up: offer to do that. */
  offerAgent: boolean;
  /** The “Add site” window is open. */
  adding: boolean;
  /** The site that the “Remove site” window asks about. */
  removing: string | null;
};

export interface Engine {
  submit(text: string): void;
  answer(opt: Option | string): void;
  revise(text: string): void;
  approve(): void;
  stop(): void;
  newSession(): void;
  rollback(v: number): void;
  ingest(event: EngineEvent): void;
  /** The demo after a page reload: end what was cut off. */
  resume(): void;
  dispose(): void;
}
