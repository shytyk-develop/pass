import { ui } from '@/lib/store';
import { OkBadge } from '../icons';

export function DeployRow({ status, ver, detail, who, time }: { status: string; ver: string; detail: string; who: string; time: string }) {
  return (
    <div className="flex items-center gap-[10px] min-h-[44px] py-[7px] pr-[8px] pl-[12px] rounded-[10px] bg-surface border border-line-soft text-[13px]">
      <OkBadge size={18} tick={10} />
      <span className="text-ok font-medium whitespace-nowrap">{status}</span>
      <span className="mono h-[20px] px-[6px] rounded-[5px] bg-surface-2 border border-line text-text text-[11px] inline-flex items-center">{ver}</span>
      <span className="flex-1 min-w-0 text-muted whitespace-nowrap overflow-hidden text-ellipsis">{detail}</span>
      <span className="mono text-[11px] text-subtle whitespace-nowrap">{who} · {time}</span>
      <button
        onClick={() => ui.openLogs('deploy')}
        className="row ease h-[26px] px-[9px] rounded-[6px] border border-line text-text-2 text-[12px]"
        style={{ background: 'none' }}
      >
        Logs
      </button>
    </div>
  );
}
