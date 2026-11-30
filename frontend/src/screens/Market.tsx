import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import MarketCard from "../components/MarketCard";
import { useApp } from "../ctx";

interface Crop { name: string; en: string; hi: string; te: string }

export default function Market() {
  const { t, lang } = useApp();
  const [crops, setCrops] = useState<Crop[]>([]);
  const [crop, setCrop] = useState("Tomato");
  const [place, setPlace] = useState("");
  const [card, setCard] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api<Crop[]>("/api/market/commodities").then(setCrops).catch(() => undefined); }, []);

  const go = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setBusy(true); setErr(null);
    try {
      const qs = new URLSearchParams({ commodity: crop, q: place });
      const r = await api<any>(`/api/market/prices?${qs}`);
      const first = (crops.find((c) => c.name === crop) as any)?.[lang] || crop;
      const g = r.geography ?? {};
      setCard({ commodity: r.commodity, commodity_local: first, place: g.scope === "district" ? g.district : g.scope === "state" ? g.state : "", scope: g.scope, n_total: g.n_total, records: r.records.slice(0, 40), stats: r.stats, freshness: r.freshness, latest_obs_date: r.latest_obs_date, provenance: r.provenance,
        median_paise_per_kg: r.stats.median_paise_per_kg ?? (r.records.length ? r.records[0].modal_paise_per_kg : null), n_markets: r.stats.n_markets || r.records.length });
    } catch (e2) {
      setCard(null);
      setErr(e2 instanceof ApiError && e2.code === "DATA_UNAVAILABLE" ? t("no_data") : e2 instanceof ApiError && e2.code === "RATE_LIMITED" ? t("error") + " (rate limit)" : t("error"));
    } finally { setBusy(false); }
  };

  return (
    <section className="mx-auto max-w-3xl space-y-3 px-3 pb-6 pt-3">
      <h2 className="text-2xl font-bold">{t("tab_market")}</h2>
      <form onSubmit={go} className="card space-y-2 p-4">
        <label className="block text-sm font-semibold">{t("search_crop")}
          <select className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 bg-white px-2" value={crop} onChange={(e) => setCrop(e.target.value)}>
            {crops.map((c) => <option key={c.name} value={c.name}>{(c as any)[lang] || c.en} ({c.name})</option>)}
          </select>
        </label>
        <label className="block text-sm font-semibold">{t("search_place")}
          <input className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 px-3" value={place} onChange={(e) => setPlace(e.target.value)} placeholder="Hyderabad" lang={lang} />
        </label>
        <button type="submit" disabled={busy} className="min-h-12 w-full rounded-xl bg-leaf-700 px-4 text-lg font-semibold text-white disabled:opacity-60">{busy ? t("loading") : t("search")}</button>
      </form>
      {err && <p className="rounded-xl bg-red-50 p-3 text-alert-700" role="alert">{err}</p>}
      {busy && <div className="space-y-2" aria-busy="true"><div className="skeleton h-24" /><div className="skeleton h-16" /></div>}
      {!busy && card && <div className="fade-in"><MarketCard data={card} /></div>}
    </section>
  );
}
