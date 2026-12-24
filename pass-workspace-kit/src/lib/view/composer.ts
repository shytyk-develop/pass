import type { WorkspaceState } from '../engine/types';
import { ENGINE } from '../config';
import { AGENTS } from '../engine/data';
import { plural } from '../format';
import type { Derived } from './derive';

/** The draft that the message changes. `leave`: what the cross on the chip does; null when there is no draft to leave. */
export type TargetVM = { label: string; leave: string | null };

function targetOf(s: WorkspaceState, d: Derived): TargetVM | null {
  if (s.awaiting || s.shipping) return null; // an answer to Pass, or nothing to write until the draft is live
  if (d.reviewing) {
    // The demo throws the draft away, and its history can't be opened.
    return { label: 'Editing draft', leave: 'Start a new request' + (ENGINE === 'api' ? '. The draft stays in the history' : '') };
  }
  // At work: where the last message went. A request that has had a draft is being changed.
  const changing = d.busy && s.messages.some((m) => m.kind === 'result' && m.reqId === s.request?.id);
  return changing ? { label: 'Editing draft', leave: null } : null; // a new request needs no label
}

export function composerView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing, working } = d;
  // Nothing to write to: no site is connected, or its history is on the way.
  const off = ENGINE === 'api' && (!s.siteId || s.load !== 'ready');
  const placeholder = off && (!s.siteId || s.openId) ? (s.siteId ? '' : 'Add a site to start') : s.restore && busy ? 'Going back to ' + (s.restore.name === 'before Pass' ? 'the site before Pass' : s.restore.name) + '…' : s.shipping ? 'Shipping the draft to the live site…' : busy ? (ENGINE === 'mock' ? 'Agents are working… press ■ to stop them' : 'Claude is on it… press ■ to stop') : s.awaiting ? 'Pick an option above, or type your own answer' : reviewing ? 'Ask for changes, e.g. “make the button bigger”' : 'Ask Pass to change ' + s.siteHost + '…';
  const composerHint = busy || off ? '' : s.awaiting ? 'Enter to answer' : reviewing ? 'or approve above' : 'Enter to send';
  const canSend = !busy && !off && s.draft.trim().length > 0;
  const agentsChip = working.length ? plural(working.length, 'agent') + ' running' : plural(AGENTS.length, 'agent');
  return {
    draft: s.draft, busy: busy || off, canStop: busy && !s.shipping, awaiting: !!s.awaiting, placeholder, composerHint, agentsChip,
    model: ENGINE === 'api' ? s.model : null, // the demo's agents are scripted
    effort: s.effort,
    target: off ? null : targetOf(s, d),
    composerBorder: s.awaiting ? 'var(--accent)' : 'var(--line)', composerGlow: s.awaiting ? '0 0 0 4px rgba(255,255,255,0.08)' : 'none',
    sendBg: canSend ? 'var(--accent)' : 'var(--accent-soft)', sendFg: canSend ? 'var(--on-accent)' : 'var(--subtle)',
  };
}
