'use client';
import { useEffect } from 'react';
import { api, ui, useWorkspace } from '@/lib/store';
import { PreviewPanel } from './preview/PreviewPanel';
import { Toast } from './preview/Toast';
import { Sidebar } from './sidebar/Sidebar';
import { AddSiteDialog } from './sites/AddSiteDialog';
import { RemoveSiteDialog } from './sites/RemoveSiteDialog';
import { RestoreDialog } from './preview/RestoreDialog';
import { ThreadPanel } from './thread/ThreadPanel';

const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement && !!t.closest('input, textarea, select, [contenteditable="true"]');

export function Workspace() {
  const adding = useWorkspace((s) => s.adding);
  const removing = useWorkspace((s) => s.removing);
  const target = useWorkspace((s) => s.target);
  // Shortcuts the UI shows: ⌘K / Ctrl+K search, N new request, Escape closes the window over the preview. 1–3 answer an open question from anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const { adding, removing, target } = useWorkspace.getState();
      if (adding || removing || target) return; // the window on top has the keyboard
      // A menu on top has kept its Escape to itself.
      if (e.key === 'Escape' && !e.isComposing && useWorkspace.getState().panel) { e.preventDefault(); ui.closePanel(); return; }
      if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        ui.focusSearch();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || e.repeat || isTyping(e.target)) return;
      if (e.key === 'n' || e.key === 'N') { e.preventDefault(); ui.newRequest(); return; }
      if (/^[1-3]$/.test(e.key) && useWorkspace.getState().awaiting && ui.answerOption(Number(e.key))) e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Relative times (“just now”, “3 h ago”) stay true while the screen is open.
  useEffect(() => {
    const id = setInterval(ui.tick, 30_000);
    return () => clearInterval(id);
  }, []);

  // Look at Claude's setup again when the person comes back from GitHub, where they merge and add the token.
  // They may have changed the site there too.
  useEffect(() => {
    const look = () => { if (useWorkspace.getState().siteId) { void api?.askAgent(); void api?.checkFit(); } };
    window.addEventListener('focus', look);
    return () => window.removeEventListener('focus', look);
  }, []);

  // The saved workspace is loaded after mount; until then the screen shows the default state.
  // On unmount the engine's timers are cleared so nothing is left running.
  useEffect(() => {
    ui.restore();
    // A reload aborts requests in flight, before pagehide. Let go first, or the abort is saved as a failed
    // request. pagehide is for mobile Safari, which may skip beforeunload.
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) ui.restore(); }; // back/forward cache
    window.addEventListener('beforeunload', ui.leave);
    window.addEventListener('pagehide', ui.leave);
    window.addEventListener('pageshow', onShow);
    return () => {
      window.removeEventListener('beforeunload', ui.leave);
      window.removeEventListener('pagehide', ui.leave);
      window.removeEventListener('pageshow', onShow);
      ui.leave();
    };
  }, []);

  return (
    <div className="bg-bg text-text h-dvh flex font-sans text-[14px] leading-[21px] antialiased overflow-hidden">
      <Sidebar />
      <ThreadPanel />
      <PreviewPanel />
      <Toast />
      {adding && <AddSiteDialog />}
      {target && <RestoreDialog key={target.v} target={target} />}
      {removing && <RemoveSiteDialog key={removing.id} site={removing} />}
    </div>
  );
}
