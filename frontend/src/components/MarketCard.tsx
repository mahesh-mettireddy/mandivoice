import { useEffect, useState } from "react";
import { rupees, useApp } from "../ctx";
import { ui } from "../i18n_ui";

/** Counts up to the value once, so the price lands with a small motion. Respects reduced motion. */
function useCountUp(target: number | null, ms = 650): number | null {
  const [v, setV] = useState<number | null>(target == null ? null : 0);
  useEffect(() => {
    if (target == null) { setV(null); return; }
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setV(target); return; }
    let raf = 0;
    const t0 = performance.now();
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / ms);
      setV(Math.round(target * (1 - Math.pow(1 - k, 3))));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

function daysOld(iso: string | undefined): number | null {
  if (!iso) return null;
  const d = new Date(iso + "T00:00:00");
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.max(0, Math.round((today.getTime() - d.getTime()) / 86_400_000));
}

function niceDate(iso: string | undefined, lang: string): string {
  if (!iso) return "–";
  try { return new Date(iso + "T00:00:00").toLocaleDateString(lang === "en" ? "en-IN" : `${lang}-IN`, { day: "numeric", month: "short" }); } catch { return iso; }
}

/** The price ticket: crop and place, the middle reported price, the range across markets, freshness and source. */
export default function MarketCard({ data }: { data: any }) {
  const { t, lang } = useApp();
  const u = (k: Parameters<typeof ui>[1]) => ui(lang, k);
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState(false);
  const st = data.stats ?? {};
  const median: number | null = data.median_paise_per_kg ?? null;
  const shownMedian = useCountUp(median);
  const fresh: string = data.freshness;
  const age = daysOld(data.latest_obs_date);
  const ageText = age === 0 ? u("today_word") : age == null ? "" : `${age} ${age === 1 ? u("day_old") : u("days_old")}`;
  const prov = data.provenance ?? {};
  const records: any[] = data.records ?? [];
  const shown = records.length;
  const total: number = data.n_total ?? shown;
  const lo: number | null = st.min_paise_per_kg ?? (records.length ? Math.min(...records.map((r) => r.modal_paise_per_kg)) : null);
  const hi: number | null = st.max_paise_per_kg ?? (records.length ? Math.max(...records.map((r) => r.modal_paise_per_kg)) : null);
  const span = lo != null && hi != null && hi > lo ? hi - lo : 0;
  const midPct = span && median != null ? Math.min(100, Math.max(0, ((median - (lo ?? 0)) / span) * 100)) : 50;
  const maxRec = Math.max(1, ...records.map((r) => r.modal_paise_per_kg ?? 0));
  const place = data.scope === "all_india" ? t("scope_all_india") : data.place;

  return (
    <article className="ticket price-ticket" aria-label={`${data.commodity_local} ${t("tab_market")}`}>
      <div className="ticket-top">
        <div className="min-w-0">
          <p className="ticket-kicker">{u("ticket_label")}</p>
          <h3 className="ticket-title">
            {data.commodity_local}
            {data.commodity_local !== data.commodity && <span lang="en" className="ticket-title-en"><span className="sr-only"> / </span>{data.commodity}</span>}
          </h3>
          {data.scope && <p className="ticket-place" data-testid="scope"><span aria-hidden="true">◉</span> {place}</p>}
        </div>
        <span className="fresh-badge" data-fresh={fresh}>
          <span className="fresh-dot" aria-hidden="true" />
          {fresh === "today" ? t("fresh_today") : fresh === "recent" ? t("fresh_recent") : t("fresh_historical")}
        </span>
      </div>

      <div className="ticket-price">
        <span className="price-big">{rupees(shownMedian)}</span>
        <span className="price-unit">{u("per_kg_short")}</span>
      </div>
      {median != null && <p className="price-sub">{rupees(median * 100)} {u("per_q")} · {u("range_mid")} {t("price").toLowerCase()}</p>}

      {span > 0 && lo != null && hi != null && (
        <div className="range" aria-label={`${u("range_low")} ${rupees(lo)}, ${u("range_high")} ${rupees(hi)}`}>
          <div className="range-track"><span className="range-fill" /><span className="range-mark" style={{ left: `${midPct}%` }} /></div>
          <div className="range-labels"><span>{u("range_low")} <b>{rupees(lo)}</b></span><span>{u("range_high")} <b>{rupees(hi)}</b></span></div>
        </div>
      )}

      <div className="ticket-facts">
        <span className="fact"><b>{u("reported")}</b> {niceDate(data.latest_obs_date, lang)}{ageText && ` · ${ageText}`}</span>
        <span className="fact"><b>{data.n_markets}</b> {u("markets_n")}</span>
        <button className="source-chip" onClick={() => setWhy(!why)} aria-expanded={why}>{u("source_chip")}</button>
      </div>

      {why && (
        <div className="provenance fade-in">
          <p className="provenance-title">{u("provenance")}</p>
          <p>{t("source")}: {prov.source}</p>
          <p>{t("licence")}: {prov.licence}</p>
          <p>{t("retrieved")}: {prov.retrieved_at ? new Date(prov.retrieved_at).toLocaleString(lang === "en" ? "en-IN" : `${lang}-IN`) : "–"} ({prov.origin})</p>
          <p>{prov.attribution}</p>
        </div>
      )}

      <div className="ticket-perforation" aria-hidden="true" />
      <button className="ticket-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span>{t("all_markets")} {total > shown ? `· ${t("showing_n_of")} ${shown} ${t("of_total")} ${total}` : `(${shown})`}</span>
        <svg aria-hidden="true" className="chev" data-open={open ? "1" : undefined} viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="m6 9 6 6 6-6" /></svg>
      </button>
      {open && (
        <ul className="market-list">
          {records.map((r, i) => (
            <li key={i} style={{ animationDelay: `${Math.min(i, 12) * 30}ms` }}>
              <span className="min-w-0"><span className="market-name">{r.market}</span><small>{r.district}, {r.state}{r.variety ? ` · ${r.variety}` : ""}</small></span>
              <span className="market-bar" aria-hidden="true"><span style={{ width: `${Math.round((100 * (r.modal_paise_per_kg ?? 0)) / maxRec)}%` }} /></span>
              <span className="market-price">{rupees(r.modal_paise_per_kg)}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="ticket-note">{t("reference_note")}</p>
    </article>
  );
}
