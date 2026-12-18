'use client';
import { useEffect } from 'react';
import { ui, useWorkspace } from '@/lib/store';
import { PreviewPanel } from './preview/PreviewPanel';
import { Toast } from './preview/Toast';
import { Sidebar } from './sidebar/Sidebar';
import { ThreadPanel } from './thread/ThreadPanel';

const isTyping = (t: EventTarget | null) =>
  t instanceof HTMLElement && !!t.closest('input, textarea, select, [contenteditable="true"]');

export function Workspace() {
  // Shortcuts the UI shows: ⌘K / Ctrl+K search, N new request. 1–3 answer an open question from anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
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

  // Toast timer lives in the engine: on unmount clear it so nothing is left running.
  useEffect(() => () => ui.reset(), []);

  return (
    <div className="bg-bg text-text h-screen min-h-[640px] flex font-sans text-[14px] leading-[21px] antialiased overflow-hidden">
      <Sidebar />
      <ThreadPanel />
      <PreviewPanel />
      <Toast />
    </div>
  );
}
