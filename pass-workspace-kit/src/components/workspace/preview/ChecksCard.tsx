import { SoftOk, Spinner } from '../icons';

type Check = { name: string; sep: string; pass: boolean; run: boolean; wait: boolean; detail: string; color: string };

export function ChecksCard({ checks, checksFor, checksColor }: { checks: Check[]; checksFor: string; checksColor: string }) {
  return (
    <div className="border border-line rounded-[12px] bg-bg overflow-hidden">
      <div className="h-[44px] px-[14px] bg-surface border-b border-line-soft flex items-center gap-[8px]">
        <span className="font-medium">Checks</span>
        <span className="mono ease ml-auto text-[12px]" style={{ color: checksColor }}>{checksFor}</span>
      </div>
      {checks.map((ck) => (
        <div key={ck.name} className="h-[44px] px-[14px] flex items-center gap-[10px]" style={{ borderTop: ck.sep }}>
          <span className="w-[18px] h-[18px] grid place-items-center">
            {ck.pass && <SoftOk className="rise" />}
            {ck.run && <Spinner size={15} />}
            {ck.wait && <span className="w-[13px] h-[13px] rounded-full border-[1.5px] border-dashed border-subtle" />}
          </span>
          <span>{ck.name}</span>
          <span className="mono ease ml-auto text-[12px]" style={{ color: ck.color }}>{ck.detail}</span>
        </div>
      ))}
    </div>
  );
}
