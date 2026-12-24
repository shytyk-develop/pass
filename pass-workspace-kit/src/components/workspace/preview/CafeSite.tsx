'use client';
// The client's site in mock mode. Warm colours live only here.
import { useWorkspace } from '@/lib/store';
import { useMockSite } from '@/lib/engine/mock-site';
import { cafeView } from '@/lib/view/cafe';
import { Cup } from '../icons';

const GROW = 'height .3s ease, padding .3s ease, background-color .3s ease, outline-color .3s ease';
const MENU: [string, string][] = [['Wiener Melange', '€4.60'], ['Apfelstrudel', '€5.90'], ['Kaiserschmarrn', '€11.50']];

export function CafeSite() {
  const s = useWorkspace();
  const m = useMockSite();
  const pv = cafeView(s, m);
  return (
    <div className="ease h-full rounded-[12px] overflow-x-hidden overflow-y-auto" style={{ background: '#f7f4ee', color: '#1f1b16', boxShadow: '0 0 0 1px var(--line), 0 30px 80px -30px rgba(0,0,0,0.9)' }}>
      <div
        className="ease h-[60px] px-[28px] flex items-center gap-[22px] text-[14px]"
        style={{ background: pv.headerBg, color: pv.headerFg, borderBottom: '1px solid rgba(31,27,22,0.08)', outline: pv.darkOl, outlineOffset: '-4px' }}
      >
        <span className="font-semibold text-[16px]">Café Linde</span>
        <span className="ml-auto" style={{ color: pv.headerMuted }}>Menu</span>
        <span style={{ color: pv.headerMuted }}>About</span>
        {pv.hoursLink && <span className="rise ease rounded-[3px]" style={{ color: pv.headerMuted, outline: pv.hoursLinkOl, outlineOffset: '4px' }}>Hours</span>}
        <span style={{ color: pv.headerMuted }}>Contact</span>
        {pv.navBook && (
          <span
            className="rise ease rounded-[8px] text-white inline-flex items-center"
            style={{ height: pv.navH, padding: '0 ' + pv.navPad, background: pv.bookBg, fontSize: pv.navFs, outline: pv.navBookOl, outlineOffset: '4px', transition: GROW }}
          >
            {pv.bookLabel}
          </span>
        )}
      </div>
      <div className="pt-[56px] px-[28px] pb-[40px] flex gap-[32px] items-center flex-wrap">
        <div className="flex-[1_1_300px]">
          <p className="text-[12px]" style={{ color: '#7b7266' }}>Gumpendorfer Straße 48, Vienna</p>
          <p className="mt-[10px] text-[44px] leading-[1.04] tracking-[-0.02em]" style={{ fontFamily: 'Georgia, serif' }}>Melange, strudel and a window seat</p>
          <p className="mt-[14px] text-[15px] leading-[23px] max-w-[28rem]" style={{ color: '#5e554a' }}>A neighbourhood coffee house in Mariahilf. Cakes baked every morning, newspapers on the rack.</p>
          <div className="mt-[22px] flex gap-[10px] text-[14px]">
            {pv.heroBook && (
              <span
                className="rise ease rounded-[9px] text-white inline-flex items-center"
                style={{ height: pv.heroH, padding: '0 ' + pv.heroPad, background: pv.bookBg, fontSize: pv.heroFs, outline: pv.heroBookOl, outlineOffset: '4px', transition: GROW }}
              >
                {pv.bookLabel}
              </span>
            )}
            <span className="h-[42px] px-[18px] rounded-[9px] inline-flex items-center" style={{ background: '#fdfbf7', border: '1px solid rgba(31,27,22,0.12)' }}>See the menu</span>
          </div>
        </div>
        <div className="flex-[0_1_240px] h-[190px] rounded-[14px] grid place-items-center" style={{ background: 'linear-gradient(160deg,#efe4d4,#dcc6a8)' }}><Cup /></div>
      </div>
      {pv.hours && (
        <div className="rise ease mx-[28px] mb-[28px] py-[18px] px-[20px] rounded-[12px]" style={{ background: '#fdfbf7', border: '1px solid rgba(31,27,22,0.08)', outline: pv.hoursOl, outlineOffset: '4px' }}>
          <p className="text-[22px]" style={{ fontFamily: 'Georgia, serif' }}>Opening hours</p>
          <div className="mt-[10px] grid grid-cols-[repeat(3,minmax(0,1fr))] gap-[12px] text-[13px]">
            <p><span className="block" style={{ color: '#7b7266' }}>Mon–Fri</span>7:30–19:00</p>
            <p><span className="block" style={{ color: '#7b7266' }}>Saturday</span>8:00–19:00</p>
            <p><span className="block" style={{ color: '#7b7266' }}>Sunday</span>{pv.sunday}</p>
          </div>
        </div>
      )}
      <div className="px-[28px] pb-[32px] grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-[12px] text-[13px]">
        {MENU.map(([name, price]) => (
          <div key={name} className="p-[14px] rounded-[10px] flex" style={{ background: '#fdfbf7', border: '1px solid rgba(31,27,22,0.07)' }}>
            <span>{name}</span><span className="ml-auto" style={{ color: '#7b7266' }}>{price}</span>
          </div>
        ))}
      </div>
    </div>
  );
}