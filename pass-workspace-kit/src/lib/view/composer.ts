import type { WorkspaceState } from '../engine/types';
import { AGENTS } from '../engine/data';
import { plural } from '../format';
import type { Derived } from './derive';

export function composerView(s: WorkspaceState, d: Derived) {
  const { busy, reviewing, working } = d;
  const placeholder = s.shipping ? 'Shipping the draft to the live site…' : busy ? 'Agents are working… press ■ to stop them' : s.awaiting ? 'Pick an option above, or type your own answer' : reviewing ? 'Ask for changes, e.g. “make the button bigger”' : 'Ask Pass to change ' + s.siteHost + '…';
  const composerHint = busy ? '' : s.awaiting ? 'Enter to answer' : reviewing ? 'or approve →' : 'Enter to send';
  const canSend = !busy && s.draft.trim().length > 0;
  const agentsChip = working.length ? plural(working.length, 'agent') + ' running' : plural(AGENTS.length, 'agent');
  return {
    draft: s.draft, busy, canStop: busy && !s.shipping, awaiting: !!s.awaiting, placeholder, composerHint, agentsChip,
    composerBorder: s.asking || s.awaiting ? 'var(--accent)' : 'var(--line)', composerGlow: s.asking || s.awaiting ? '0 0 0 4px rgba(255,255,255,0.08)' : 'none',
    sendBg: canSend ? 'var(--accent)' : 'var(--accent-soft)', sendFg: canSend ? 'var(--on-accent)' : 'var(--subtle)',
  };
}
