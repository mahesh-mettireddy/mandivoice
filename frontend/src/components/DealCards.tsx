import { useState } from "react";
import { api, ApiError } from "../api";
import { kg, rupees, useApp } from "../ctx";
import ApprovalCard from "./ApprovalCard";
import { useApprovalSlot } from "./useApprovalSlot";

export function ListingCard({ data, onChanged }: { data: any; onChanged?: () => void }) {
  const { t } = useApp();
  const { card, show: setCard, queued } = useApprovalSlot();
  const [err, setErr] = useState<string | null>(null);
  const propose = async () => {
    try { const r = await api<any>(`/api/listings/${data.id}/publish-proposal`, { method: "POST" }); setCard(r.card); } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  const close = async () => { try { await api(`/api/listings/${data.id}/close`, { method: "POST" }); onChanged?.(); } catch { setErr(t("error")); } };
  return (
    <article className="rounded-2xl border border-leaf-100 bg-white p-3" data-testid="my-listing">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="text-lg font-bold">{data.commodity}{data.variety ? ` (${data.variety})` : ""}</h4>
        <span className="rounded-full bg-soil-100 px-3 py-1 text-sm font-semibold">{data.status}</span>
      </div>
      <p>{kg(data.quantity_available_g)} · {data.ask_price_paise_per_kg ? `${rupees(data.ask_price_paise_per_kg)} ${t("per_kg")}` : "–"} {data.total_value_paise ? `· ${rupees(data.total_value_paise)}` : ""}</p>
      <p className="text-sm text-soil-700">{data.district}, {data.state}{data.available_until ? ` · until ${data.available_until}` : ""}</p>
      {data.price_warning?.code === "out_of_band" && <p className="text-sm font-semibold text-alert-700">⚠ {t("price_warning")}</p>}
      <div className="mt-2 flex flex-wrap gap-2">
        {data.status === "DRAFT" && data.ask_price_paise_per_kg && !(card || queued) && <button className="min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={propose}>{t("approve_publish")}…</button>}
        {(data.status === "DRAFT" || data.status === "PUBLISHED") && <button className="min-h-12 rounded-xl border border-soil-700 px-4" onClick={close}>{t("close")}</button>}
      </div>
      {card && <div className="mt-2"><ApprovalCard card={card} onDone={() => onChanged?.()} /></div>}
      {queued && <p className="mt-2 rounded-xl bg-leaf-100 p-2 text-sm font-semibold text-leaf-900" role="status">{t("approval_at_top")}</p>}
      {err && <p className="text-alert-700" role="alert">{err}</p>}
    </article>
  );
}

export function MatchCard({ data }: { data: any }) {
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  const [price, setPrice] = useState<number>(Math.round(data.ask_price_paise_per_kg / 100));
  const availKg = Math.round(data.available_g / 1000);
  const wantedKg = data.wanted_g ? Math.round(data.wanted_g / 1000) : 0;
  // the buyer's own requested amount is kept; with no request the field starts empty instead of taking all the stock (MV-08)
  const [qty, setQty] = useState<number>(wantedKg > 0 ? Math.min(wantedKg, availKg) : 0);
  const { card, show: setCard, queued } = useApprovalSlot();
  const [err, setErr] = useState<string | null>(null);
  const ref = String(data.listing_id ?? "").slice(-6).toUpperCase();
  const send = async () => {
    setErr(null);
    if (qty <= 0 || qty > availKg) { setErr(`${t("qty")}: 1 – ${availKg} kg`); return; }
    try {
      const d = await api<any>("/api/offers/draft", { method: "POST", json: { listing_id: data.listing_id, quantity: { value: qty, unit: "kg" }, price: { value: price, per: "kg" } } });
      const r = await api<any>(`/api/offers/${d.id}/propose`, { method: "POST" });
      setCard(r.card);
    } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  return (
    <article className="rounded-2xl border border-leaf-100 bg-white p-3" data-testid="match-card">
      <div className="flex justify-between gap-2"><h4 className="font-bold">{data.seller_display_name} <span className="text-sm font-normal text-soil-700">@{data.seller_handle}</span></h4><span className="rounded-full bg-leaf-100 px-2 text-sm font-semibold">{data.score}/100</span></div>
      <p className="text-xs text-soil-700" data-testid="listing-ref">{t("listing_ref")} #{ref}</p>
      <p>{data.commodity} · {kg(data.available_g)} · <b>{rupees(data.ask_price_paise_per_kg)}</b> {t("per_kg")}</p>
      <p className="text-sm text-soil-700">{data.district}, {data.state}</p>
      <ul className="mt-1 flex flex-wrap gap-1 text-xs">{(data.reasons ?? []).map((r: any) => <li key={r.code} className="rounded-full bg-soil-100 px-2 py-0.5">{r.code} +{r.points}</li>)}</ul>
      {!open && !(card || queued) && <button data-testid="offer-open" className="mt-2 min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={() => setOpen(true)}>{t("new_offer")}</button>}
      {open && !(card || queued) && (
        <div className="mt-2 space-y-2 rounded-xl bg-leaf-50 p-2">
          <Stepper label={`${t("qty")} (kg, max ${availKg})`} value={qty} step={50} min={0} max={availKg} onChange={setQty} />
          <Stepper label={`${t("price")} (₹ ${t("per_kg")})`} value={price} step={1} min={1} max={100000} onChange={setPrice} />
          <button data-testid="offer-send" className="min-h-12 w-full rounded-xl bg-leaf-700 font-semibold text-white" onClick={send}>{t("approve_send")}…</button>
        </div>
      )}
      {card && <div className="mt-2"><ApprovalCard card={card} /></div>}
      {queued && <p className="mt-2 rounded-xl bg-leaf-100 p-2 text-sm font-semibold text-leaf-900" role="status">{t("approval_at_top")}</p>}
      {err && <p className="text-alert-700" role="alert">{err}</p>}
    </article>
  );
}

export function Stepper({ label, value, step, min, max, onChange }: { label: string; value: number; step: number; min: number; max: number; onChange: (n: number) => void }) {
  return (
    <div>
      <div className="text-sm font-semibold">{label}</div>
      <div className="flex items-center gap-2">
        <button type="button" aria-label="decrease" className="h-12 w-12 rounded-xl border border-leaf-600 text-2xl" onClick={() => onChange(Math.max(min, value - step))}>−</button>
        <input inputMode="decimal" aria-label={label} className="min-h-12 w-28 rounded-xl border border-leaf-600 text-center text-lg" value={value} onChange={(e) => { const n = Number(e.target.value); if (!Number.isNaN(n)) onChange(Math.min(max, Math.max(0, n))); }} />
        <button type="button" aria-label="increase" className="h-12 w-12 rounded-xl border border-leaf-600 text-2xl" onClick={() => onChange(Math.min(max, value + step))}>+</button>
      </div>
    </div>
  );
}

export function EmptyMarketCard({ data }: { data: any }) {
  const { t } = useApp();
  const [qty, setQty] = useState(500);
  const { card, show: setCard, queued } = useApprovalSlot();
  const [err, setErr] = useState<string | null>(null);
  const post = async () => {
    try {
      const r = await api<any>("/api/requirements", { method: "POST", json: { commodity: data.commodity, quantity: { value: qty, unit: "kg" } } });
      const p = await api<any>(`/api/requirements/${r.id}/publish-proposal`, { method: "POST" });
      setCard(p.card);
    } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  return (
    <article className="rounded-2xl border border-dashed border-leaf-600 bg-leaf-50 p-3">
      <p className="font-semibold">{data.commodity}: {t("nothing_yet")}</p>
      {!(card || queued) && <>
        <Stepper label={`${t("qty")} (kg)`} value={qty} step={50} min={1} max={100000} onChange={setQty} />
        <button className="mt-2 min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={post}>{t("my_requirements")}…</button>
      </>}
      {card && <div className="mt-2"><ApprovalCard card={card} /></div>}
      {queued && <p className="mt-2 rounded-xl bg-leaf-100 p-2 text-sm font-semibold text-leaf-900" role="status">{t("approval_at_top")}</p>}
      {err && <p className="text-alert-700" role="alert">{err}</p>}
    </article>
  );
}

export function HistoryCard({ data }: { data: any }) {
  const { t } = useApp();
  return (
    <ul className="space-y-2">
      {(data.trades ?? []).map((v: any) => (
        <li key={v.id} className="rounded-2xl border border-leaf-100 bg-white p-3">
          <div className="flex justify-between"><b>{v.terms.commodity}</b><span className="text-sm">{v.status}</span></div>
          <p>{kg(v.terms.quantity_g)} · {rupees(v.terms.price_paise_per_kg)} {t("per_kg")} · <b>{rupees(v.terms.total_paise)}</b></p>
          <p className="text-sm text-soil-700">{v.counterparty.display_name} (@{v.counterparty.handle}) · {v.committed_at?.slice(0, 10) ?? ""}</p>
          {v.receipt_id && <a className="inline-block min-h-12 py-3 text-leaf-700 underline" href={`#receipt-${v.receipt_id}`} onClick={() => window.dispatchEvent(new CustomEvent("open-receipt", { detail: v.receipt_id }))}>{t("receipt")} #{v.receipt_no}</a>}
        </li>
      ))}
    </ul>
  );
}

export function RequirementCard({ data, onChanged }: { data: any; onChanged?: () => void }) {
  const { t } = useApp();
  const { card, show: setCard, queued } = useApprovalSlot();
  const [err, setErr] = useState<string | null>(null);
  const propose = async () => {
    try { const r = await api<any>(`/api/requirements/${data.id}/publish-proposal`, { method: "POST" }); setCard(r.card); } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  return (
    <article className="rounded-2xl border border-leaf-100 bg-white p-3">
      <h4 className="text-lg font-bold">{data.commodity}</h4>
      <p>{kg(data.quantity_required_g)}</p>
      {data.status === "DRAFT" && !(card || queued) && <button className="mt-2 min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={propose}>{t("approve_publish")}…</button>}
      {card && <div className="mt-2"><ApprovalCard card={card} onDone={() => onChanged?.()} /></div>}
      {queued && <p className="mt-2 rounded-xl bg-leaf-100 p-2 text-sm font-semibold text-leaf-900" role="status">{t("approval_at_top")}</p>}
      {err && <p className="text-alert-700" role="alert">{err}</p>}
    </article>
  );
}
