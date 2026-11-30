import { useState } from "react";
import { rupees, useApp } from "../ctx";

export default function MarketCard({ data }: { data: any }) {
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  const st = data.stats ?? {};
  const median: number | null = data.median_paise_per_kg ?? null;
  const fresh: string = data.freshness;
  const freshLabel = fresh === "today" ? t("fresh_today") : fresh === "recent" ? t("fresh_recent") : t("fresh_historical");
  const freshIcon = fresh === "today" ? "●" : fresh === "recent" ? "◐" : "○";
  const prov = data.provenance ?? {};
  const shown: number = data.records?.length ?? 0;
  const total: number = data.n_total ?? shown;
  return (
    <article className="card p-4" aria-label={`${data.commodity_local} ${t("tab_market")}`}>
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xl font-bold text-leaf-900">
          {data.commodity_local}
          {data.commodity_local !== data.commodity && <span lang="en" className="ml-2 text-sm font-normal text-soil-700"><span className="sr-only"> / </span>({data.commodity})</span>}
        </h3>
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${fresh === "today" ? "bg-leaf-100 text-leaf-900" : fresh === "recent" ? "bg-amber-100 text-sun-600" : "bg-red-100 text-alert-700"}`}>
          <span aria-hidden="true">{freshIcon} </span>{freshLabel} · {data.latest_obs_date}
        </span>
      </header>
      {data.scope && <p className="text-sm font-semibold text-soil-700" data-testid="scope">{data.scope === "all_india" ? t("scope_all_india") : data.place}</p>}
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <div className="col-span-3 rounded-xl bg-leaf-50 p-3">
          <div className="text-sm text-leaf-700">{t("middle")} · {t("per_kg")}</div>
          <div className="text-4xl font-bold text-leaf-900">{rupees(median)}</div>
          {median != null && <div className="text-sm text-soil-700">{rupees(median * 100)} {t("per_quintal")}</div>}
        </div>
        {!st.identical_prices && st.min_paise_per_kg != null && (
          <>
            <div className="rounded-xl bg-soil-100 p-2"><div className="text-xs">{t("lowest")}</div><div className="font-semibold">{rupees(st.min_paise_per_kg)}</div></div>
            <div className="rounded-xl bg-soil-100 p-2"><div className="text-xs">{t("highest")}</div><div className="font-semibold">{rupees(st.max_paise_per_kg)}</div></div>
          </>
        )}
        <div className="rounded-xl bg-soil-100 p-2"><div className="text-xs">{t("markets")}</div><div className="font-semibold">{data.n_markets}</div></div>
      </div>
      <button className="mt-3 min-h-12 w-full rounded-xl border border-leaf-600 px-4 text-leaf-700" onClick={() => setOpen(!open)} aria-expanded={open}>
        {t("all_markets")} {total > shown ? `· ${t("showing_n_of")} ${shown} ${t("of_total")} ${total}` : `(${shown})`} {open ? "▲" : "▼"}
      </button>
      {open && (
        <ul className="mt-2 divide-y divide-soil-100 text-sm">
          {(data.records ?? []).map((r: any, i: number) => (
            <li key={i} className="flex justify-between gap-2 py-2">
              <span>{r.market}<span className="block text-xs text-soil-700">{r.district}, {r.state} · {r.variety} {r.grade}</span></span>
              <span className="whitespace-nowrap font-semibold">{rupees(r.modal_paise_per_kg)}</span>
            </li>
          ))}
        </ul>
      )}
      <footer className="mt-3 border-t border-soil-100 pt-2 text-xs text-soil-700">
        <p className="font-semibold">{t("reference_note")}</p>
        <p>{t("source")}: {prov.source} · {t("licence")}: {prov.licence}</p>
        <p>{t("retrieved")}: {prov.retrieved_at} ({prov.origin})</p>
        <p>{prov.attribution}</p>
      </footer>
    </article>
  );
}
