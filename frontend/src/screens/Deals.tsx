import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import ApprovalCard from "../components/ApprovalCard";
import { EmptyMarketCard, ListingCard, MatchCard, Stepper } from "../components/DealCards";
import { OfferFromMe, OfferToMe, TradeCard } from "../components/InboxCards";
import { DealsHostCtx } from "../components/useApprovalSlot";
import { useApp } from "../ctx";
import { ui } from "../i18n_ui";

interface Crop { name: string; en: string; hi: string; te: string }

function SellForm({ onChanged }: { onChanged: () => void }) {
  const { t, lang, me } = useApp();
  const [crops, setCrops] = useState<Crop[]>([]);
  const [crop, setCrop] = useState("Tomato");
  const [qty, setQty] = useState(500);
  const [unit, setUnit] = useState("kg");
  const [price, setPrice] = useState(20);
  const [per, setPer] = useState("kg");
  const [draft, setDraft] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Crop[]>("/api/market/commodities").then(setCrops).catch(() => undefined); }, []);
  const save = async () => {
    setErr(null);
    try {
      const d = await api<any>("/api/listings", { method: "POST", json: { commodity: crop, quantity: { value: qty, unit }, ask_price: { value: price, per }, state: me.user?.state, district: me.user?.district } });
      setDraft(d); onChanged();
    } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  return (
    <details className="rounded-2xl bg-white p-3 shadow-sm">
      <summary className="min-h-12 cursor-pointer py-2 text-lg font-bold">{t("my_listings")} +</summary>
      <div className="space-y-2">
        <label className="block text-sm font-semibold">{t("commodity")}
          <select className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 bg-white px-2" value={crop} onChange={(e) => setCrop(e.target.value)}>
            {crops.map((c) => <option key={c.name} value={c.name}>{(c as any)[lang] || c.en} ({c.name})</option>)}</select></label>
        <Stepper label={t("qty")} value={qty} step={50} min={1} max={1000000} onChange={setQty} />
        <select aria-label="unit" className="min-h-12 rounded-xl border border-leaf-600 bg-white px-2" value={unit} onChange={(e) => setUnit(e.target.value)}><option value="kg">kg</option><option value="quintal">quintal</option><option value="tonne">tonne</option></select>
        <Stepper label={`${t("price")} (₹)`} value={price} step={1} min={1} max={10000000} onChange={setPrice} />
        <select aria-label="price unit" className="min-h-12 rounded-xl border border-leaf-600 bg-white px-2" value={per} onChange={(e) => setPer(e.target.value)}><option value="kg">{t("per_kg")}</option><option value="quintal">{t("per_quintal")}</option><option value="tonne">per tonne</option></select>
        <button className="min-h-12 w-full rounded-xl bg-leaf-700 font-semibold text-white" onClick={save}>{t("save")}</button>
        {draft && <ListingCard data={draft} onChanged={onChanged} />}
        {err && <p className="text-alert-700" role="alert">{err}</p>}
      </div>
    </details>
  );
}

function BuyForm() {
  const { t, lang, me } = useApp();
  const [crops, setCrops] = useState<Crop[]>([]);
  const [crop, setCrop] = useState("Tomato");
  const [res, setRes] = useState<any>(null);
  const [wanted, setWanted] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Crop[]>("/api/market/commodities").then(setCrops).catch(() => undefined); }, []);
  const find = async () => {
    setErr(null);
    try { setRes(await api<any>(`/api/sellers?${new URLSearchParams({ commodity: crop, state: me.user?.state ?? "", district: me.user?.district ?? "" })}`)); }
    catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  return (
    <details className="rounded-2xl bg-white p-3 shadow-sm" data-testid="find-sellers">
      <summary className="min-h-12 cursor-pointer py-2 text-lg font-bold">{t("browse")} +</summary>
      <div className="space-y-2">
        <select aria-label={t("commodity")} className="min-h-12 w-full rounded-xl border border-leaf-600 bg-white px-2" value={crop} onChange={(e) => setCrop(e.target.value)}>
          {crops.map((c) => <option key={c.name} value={c.name}>{(c as any)[lang] || c.en} ({c.name})</option>)}</select>
        <Stepper label={`${t("qty")} (kg)`} value={wanted} step={50} min={0} max={1000000} onChange={setWanted} />
        <button className="min-h-12 w-full rounded-xl bg-leaf-700 font-semibold text-white" onClick={find}>{t("search")}</button>
        {res && (res.candidates.length
          ? res.candidates.map((c: any) => <MatchCard key={c.listing_id} data={{ ...c, wanted_g: wanted > 0 ? wanted * 1000 : null }} />)
          : <><p className="font-semibold" role="status">{t("no_sellers_found")}</p><EmptyMarketCard data={{ commodity: crop }} /></>)}
        {err && <p className="text-alert-700" role="alert">{err}</p>}
      </div>
    </details>
  );
}

export default function Deals() {
  const { t, lang, me, inbox, refreshInbox, go } = useApp();
  const [mine, setMine] = useState<any>({ listings: [], requirements: [] });
  const [help, setHelp] = useState(() => localStorage.getItem("mv_help") !== "0");
  const loadMine = async () => { try { setMine(await api<any>("/api/listings/mine")); } catch { /* signed out */ } };
  const load = async () => { await loadMine(); refreshInbox(); };
  useEffect(() => { if (me.authenticated) void load(); }, [me.authenticated]); // eslint-disable-line react-hooks/exhaustive-deps
  // stock changes when a trade commits: refresh the listings each time the inbox is refreshed
  useEffect(() => { if (me.authenticated && inbox) void loadMine(); }, [inbox]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!me.authenticated) {
    return (
      <section className="explain">
        <div className="explain-hero">
          <h2>{ui(lang, "explain_title")}</h2>
          <p>{ui(lang, "explain_sub")}</p>
          <button className="cta mt-4" onClick={() => go("account")}>{t("sign_in")} / {t("register")}</button>
        </div>
        <div className="explain-steps">
          {([["ex_list", "ex_list_d"], ["ex_match", "ex_match_d"], ["ex_offer", "ex_offer_d"], ["ex_both", "ex_both_d"], ["ex_receipt", "ex_receipt_d"]] as const).map(([k, d], i) => (
            <div key={k} className="explain-step" data-key={k === "ex_both" ? "1" : undefined} style={{ animationDelay: `${80 + i * 70}ms` }}>
              <span className="n">{i + 1}</span>
              <b>{ui(lang, k)}</b>
              <small>{ui(lang, d)}</small>
            </div>
          ))}
        </div>
      </section>
    );
  }
  const ib = inbox ?? {};
  return (
    <DealsHostCtx.Provider value={true}>
    <section className="mx-auto max-w-3xl space-y-3 px-3 pb-6 pt-3">
      <h2 className="text-xl font-bold">{t("deals_title")}</h2>
      {help && (
        <div className="rounded-2xl bg-sun-500/15 p-3 text-sm" role="note">
          <p>{t("help_solo")}</p><p className="mt-1">{t("steps_sell")}</p>
          <button className="mt-1 min-h-12 underline" onClick={() => { localStorage.setItem("mv_help", "0"); setHelp(false); }}>{t("close")}</button>
        </div>
      )}
      {(ib.pending_cards ?? []).length > 0 && <div className="space-y-2">{ib.pending_cards.map((c: any) => <ApprovalCard key={c.data.pending_id} card={c} onDone={load} />)}</div>}
      <h3 className="font-bold">{t("inbox")}</h3>
      {(ib.offers_to_me ?? []).map((o: any) => <OfferToMe key={o.id} o={o} onChanged={load} />)}
      {(ib.trades_awaiting_me ?? []).map((v: any) => <TradeCard key={v.id} v={v} onChanged={load} />)}
      {(ib.offers_from_me ?? []).map((o: any) => <OfferFromMe key={o.id} o={o} onChanged={load} />)}
      {(ib.notices ?? []).slice(0, 8).map((n: any, i: number) => n.trade
        ? <TradeCard key={"n" + i} v={n.trade} onChanged={load} />
        : <p key={"n" + i} className="rounded-xl bg-white p-2 text-sm">{n.kind.replace(/_/g, " ")}{n.offer ? ` · ${n.offer.listing?.commodity}` : ""}</p>)}
      {!(ib.offers_to_me?.length || ib.trades_awaiting_me?.length || ib.offers_from_me?.length || ib.notices?.length) && <p className="text-soil-700">{t("nothing_yet")}</p>}
      <SellForm onChanged={load} />
      <BuyForm />
      <h3 className="font-bold">{t("my_listings")}</h3>
      {mine.listings.length === 0 ? <p className="text-soil-700">{t("nothing_yet")}</p> : mine.listings.map((l: any) => <ListingCard key={l.id} data={l} onChanged={load} />)}
    </section>
    </DealsHostCtx.Provider>
  );
}
