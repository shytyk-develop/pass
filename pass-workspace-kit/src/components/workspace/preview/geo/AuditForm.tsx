'use client';
import { useEffect, useState, type ReactNode } from 'react';
import { useAction } from '@/lib/action';
import { auditor, CREDITS, LIMITS, MAX_MARKET, MAX_QUESTIONS, places, typed } from '@/lib/audit';
import type { ApiGeo, Customers } from '@/lib/engine/client';
import { plural } from '@/lib/format';
import { CLAUDE, fullName, siteKey } from '@/lib/models';
import { api, ui, useWorkspace } from '@/lib/store';
import type { Hold } from '@/lib/view/geo';
import { ActionButton } from '../../ActionButton';
import { Fold } from '../../Fold';
import { Chevron, Warn } from '../../icons';
import { QUIET, Scroll, Title } from '../WindowParts';
import { OlostepKey } from './Olostep';
import { FIELD } from './parts';

/** Before every audit: who the customers are, what it takes, and who can read along. */
export function AuditForm({ site, geo, closed, done }: { site: string; geo: ApiGeo; closed: Hold; done: () => void }) {
  const { customers, olostep, questions } = geo;
  const { status, error, start } = useAction();
  const { countries, languages, reports } = places();
  const [who, setWho] = useState<Customers>(() => typed.customers.get(site) ?? {
    // A site may say something about itself that is not in the lists.
    country: countries.some((o) => o.code === customers.country) ? customers.country : '', language: languages.some((o) => o.code === customers.language) ? customers.language : '', market: customers.market, report_language: customers.report_language,
  });
  const [guessed, setGuessed] = useState(!customers.known && !typed.customers.has(site) && !!(who.country || who.language));
  const type = (next: Customers) => { typed.customers.set(site, next); setWho(next); setGuessed(false); };
  const leave = () => { typed.customers.delete(site); done(); };
  const agent = useWorkspace((s) => s.agent);
  const repo = useWorkspace((s) => s.sites.find((x) => x.id === s.siteId)?.repo);
  const other = useWorkspace((s) => s.choice.provider !== CLAUDE);
  const name = useWorkspace((s) => { const { provider, model } = auditor(s); return fullName(s.catalogue, provider, model); });
  const pays = agent && siteKey(agent, CLAUDE)?.auth;
  useEffect(() => { if (!useWorkspace.getState().agent) void api?.askAgent(); }, []);
  const [wants, setWants] = useState(true);
  const asks = olostep.ready && wants;
  // The questions belong to the customers. For others new ones are written, up to ten.
  const kept = customers.known && who.country === customers.country && who.language === customers.language && questions.length > 0;
  // Whoever is being asked already is not asked by this audit as well.
  const asked = geo.answers?.status === 'running';
  const [adds, setAdds] = useState(false);
  const count = kept ? questions.length : MAX_QUESTIONS;
  const most = asked ? count * CREDITS.google : kept ? olostep.audit_credits : MAX_QUESTIONS * (CREDITS.google + CREDITS.answer * CREDITS.assistants);
  const ready = who.country && who.language && !closed;
  const begin = () => { if (ready) void start(() => api?.startAudit({ ...who, market: who.market.trim() }, asks), (ok) => { if (ok) leave(); }); };
  return (
    <Scroll>
      <form className="max-w-[560px] flex flex-col gap-[20px] text-[14px] leading-[20px]" onSubmit={(e) => { e.preventDefault(); begin(); }}>
        <div className="pr-[44px]">
          <Title>Full audit</Title>
          <p className="mt-[4px] text-muted">Claude searches the web as your customers do, then reads the code of the site. It changes nothing</p>
        </div>
        <div className="grid grid-cols-1 @min-[420px]:grid-cols-2 gap-[12px]">
          <Choose label="Country of your customers" value={who.country} options={countries} pick={(country) => type({ ...who, country })} />
          <Choose label="Their language" value={who.language} options={languages} pick={(language) => type({ ...who, language })} />
        </div>
        {guessed && <p className="-mt-[12px] text-[13px] text-muted">This is a guess from the site itself. Correct it if it’s wrong</p>}
        <label className="flex flex-col gap-[6px]">
          <span className="text-[13px] font-medium">Market <span className="font-normal text-subtle">· optional</span></span>
          <input value={who.market} maxLength={MAX_MARKET} onChange={(e) => type({ ...who, market: e.target.value })} placeholder="Companies in the south that plan a team day" autoComplete="off" className={FIELD} />
          <span className="text-[13px] text-muted">Who buys and where, in your own words. It goes into the searches, so nothing confidential</span>
        </label>
        <Choose label="Language of the report" value={who.report_language} options={reports} pick={(report_language) => type({ ...who, report_language })} />
        {olostep.ready && (
          <label className="flex items-start gap-[10px] cursor-pointer">
            <input type="checkbox" checked={wants} onChange={(e) => setWants(e.target.checked)} className="flex-none w-[16px] h-[16px] mt-[2px] accent-[var(--accent)]" />
            <span>
              Also ask Google{!asked && <> and {CREDITS.assistants} AI assistants</>}
              <span className="block text-[13px] text-muted">{wants ? <>Up to <span className="text-text">{most} credits</span> at Olostep for {kept ? plural(questions.length, 'question') : 'up to ' + MAX_QUESTIONS + ' questions, which Claude writes first'}</> : 'No credits at Olostep are used'}{asked && '. The AI assistants are being asked already, so this audit doesn’t ask them again'}</span>
            </span>
          </label>
        )}
        {!olostep.ready && (
          <div>
            <button type="button" onClick={() => setAdds(!adds)} aria-expanded={adds} className={QUIET + ' !h-auto min-h-[32px] py-[6px] !whitespace-normal text-left'}>{olostep.problem ? 'The Olostep key doesn’t work' : 'Also ask Google and AI assistants'}</button>
            <Fold open={adds} lazy><div className="pt-[12px]"><OlostepKey olostep={olostep}>See where your site stands in Google, and whether AI assistants name you. This needs a key of Olostep.</OlostepKey></div></Fold>
          </div>
        )}
        <ul className="m-0 p-0 list-none flex flex-col gap-[8px] text-[13px] leading-[20px] text-muted">
          <li>{name} works in your GitHub Actions. {other ? 'So far only Claude can do an audit' : 'Another model can be chosen in the chat'}</li>
          <li>At most {LIMITS.searches} searches and {LIMITS.pages} opened pages, and up to {LIMITS.minutes} minutes for each of the two {asks ? 'long ' : ''}steps</li>
          {pays && <li>{pays === 'subscription' ? 'It uses the limits of your Claude subscription' : 'Your Anthropic account pays: up to about $1.20 for the searches, and the model’s tokens on top'}</li>}
          {asks ? <li>Google is asked for the whole country. In one town it can show something else</li> : <li>The search is Claude’s own. It doesn’t show the local results of Google</li>}
          {agent?.public && <li className="flex gap-[8px]"><Warn size={14} className="flex-none mt-[3px] text-warn" /><span><span className="text-text">{repo}</span> is public: anyone can read the task on GitHub, and the report too until Pass has taken it, a day at most</span></li>}
        </ul>
        <div className="flex flex-wrap items-center gap-[8px]">
          <ActionButton type="submit" status={status} disabled={!ready && status === 'idle'} busy="Starting…" done="Started" failed="Not started">Start the audit</ActionButton>
          <button type="button" onClick={leave} className={QUIET + ' !h-[36px]'}>Cancel</button>
          {closed?.agent && <button type="button" onClick={() => ui.addKey(CLAUDE)} className={QUIET + ' !h-[36px]'}>Set up Claude</button>}
        </div>
        {closed ? <p className="text-[13px] text-warn">{closed.text}</p> : !ready && <p className="text-[13px] text-muted">Choose the country and the language first</p>}
        {error && <p role="alert" className="text-[13px] text-[#ff8589] [overflow-wrap:anywhere]">{error}</p>}
      </form>
    </Scroll>
  );
}

function Choose({ label, value, options, pick }: { label: string; value: string; options: { code: string; name: string }[]; pick: (code: string) => void }): ReactNode {
  return (
    <label className="flex flex-col gap-[6px]">
      <span className="text-[13px] font-medium">{label}</span>
      <span className="relative">
        <select value={options.some((o) => o.code === value) ? value : ''} onChange={(e) => pick(e.target.value)} className={FIELD + ' appearance-none pr-[36px] truncate [color-scheme:dark] ' + (value ? '' : 'text-muted')}>
          <option value="" disabled>Choose</option>
          {options.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
        </select>
        <Chevron size={14} className="absolute right-[12px] top-[13px] rotate-90 text-subtle pointer-events-none" />
      </span>
    </label>
  );
}
