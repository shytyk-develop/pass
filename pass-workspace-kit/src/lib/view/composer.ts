import type { WorkspaceState } from '../engine/types';
import { ENGINE } from '../config';
import { AGENTS } from '../engine/data';
import { plural } from '../format';
import type { Derived } from './derive';

export function composerView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing, working } = d;
  // Nothing to write to: no site is connected, or its history is on the way.
  const off = ENGINE === 'api' && (!s.siteId || s.load !== 'ready');
  const placeholder = off ? (s.siteId ? '' : 'Add a site to start') : s.shipping ? 'Shipping the draft to the live site…' : busy ? (ENGINE === 'mock' ? 'Agents are working… press ■ to stop them' : s.stopping ? 'Stopping…' : 'Claude is on it… press ■ to stop') : s.awaiting ? 'Pick an option above, or type your own answer' : reviewing ? 'Ask for changes, e.g. “make the button bigger”' : 'Ask Pass to change ' + s.siteHost + '…';
  const composerHint = busy || off ? '' : s.awaiting ? 'Enter to answer' : reviewing ? 'or approve →' : 'Enter to send';
  const canSend = !busy && !off && s.draft.trim().length > 0;
  const agentsChip = ENGINE === 'api' ? 'Claude' : working.length ? plural(working.length, 'agent') + ' running' : plural(AGENTS.length, 'agent');
  return {
    draft: s.draft, busy: busy || off, canStop: busy && !s.shipping, stopping: s.stopping, awaiting: !!s.awaiting, placeholder, composerHint, agentsChip,
    composerBorder: s.asking || s.awaiting ? 'var(--accent)' : 'var(--line)', composerGlow: s.asking || s.awaiting ? '0 0 0 4px rgba(255,255,255,0.08)' : 'none',
    sendBg: canSend ? 'var(--accent)' : 'var(--accent-soft)', sendFg: canSend ? 'var(--on-accent)' : 'var(--subtle)',
  };
}
