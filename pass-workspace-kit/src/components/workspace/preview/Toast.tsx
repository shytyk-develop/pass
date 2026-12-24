'use client';
import { useWorkspace } from '@/lib/store';
import { OkBadge } from '../icons';

export function Toast() {
  const toast = useWorkspace((s) => s.toast);
  if (!toast) return null;
  return (
    <div
      key={toast.tag}
      className="toast pointer-events-none fixed right-[28px] bottom-[104px] h-[46px] px-[16px] rounded-[12px] bg-surface-2 border border-line flex items-center gap-[10px] z-10"
      style={{ boxShadow: '0 16px 40px rgba(0,0,0,0.6)' }}
    >
      <OkBadge size={20} tick={10} />{toast.text}
    </div>
  );
}
