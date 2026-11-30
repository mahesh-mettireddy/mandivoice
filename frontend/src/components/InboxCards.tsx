import { useState } from "react";
import { api, ApiError } from "../api";
import { kg, rupees, useApp } from "../ctx";
import ApprovalCard from "./ApprovalCard";
import ReceiptLink from "./ReceiptLink";
import { useApprovalSlot } from "./useApprovalSlot";
import { Stepper } from "./DealCards";

export function OfferToMe({ o, onChanged }: { o: any; onChanged: () => void }) {
  const { t } = useApp();
  const [counter, setCounter] = useState(false);
  const [price, setPrice] = useState(Math.round(o.price_paise_per_kg / 100));
  const { card, show: setCard, queued } = useApprovalSlot();
  const [chain, setChain] = useState<any[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<void>) => { setErr(null); try { await fn(); } catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); } };
  return (
    <article className="rounded-2xl border-2 border-leaf-600 bg-white p-3">
      <div className="flex flex-wrap justify-between gap-2"><b>{t("offer_from")} {o.from_name} (@{o.from_handle})</b><span className="text-sm">v{o.version}</span></div>
      <p>{o.listing?.commodity} · {kg(o.quantity_g)} · <b>{rupees(o.price_paise_per_kg)}</b> {t("per_kg")} · <b>{rupees(o.total_paise)}</b></p>
      {!(card || queued) && (
        <div className="mt-2 flex flex-wrap gap-2">
          <button data-testid="offer-accept" className="min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={() => run(async () => setCard((await api<any>(`/api/offers/${o.id}/accept`, { method: "POST" })).card))}>{t("accept")}</button>
          <button className="min-h-12 rounded-xl border border-leaf-600 px-4" onClick={() => setCounter(!counter)}>{t("counter")}</button>
          <button className="min-h-12 rounded-xl border border-alert-700 px-4 text-alert-700" onClick={() => run(async () => { await api(`/api/offers/${o.id}/decline`, { method: "POST" }); onChanged(); })}>{t("decline")}</button>
          <button className="min-h-12 px-3 text-sm underline" onClick={() => run(async () => setChain((await api<any>(`/api/offers/${o.id}/chain`)).chain))}>{t("timeline")}</button>
        </div>
      )}
      {counter && !(card || queued) && (
        <div className="mt-2 space-y-2 rounded-xl bg-leaf-50 p-2">
          <Stepper label={`${t("price")} (₹ ${t("per_kg")})`} value={price} step={1} min={1} max={100000} onChange={setPrice} />
          <button className="min-h-12 w-full rounded-xl bg-leaf-700 font-semibold text-white" onClick={() => run(async () => setCard((await api<any>(`/api/offers/${o.id}/counter`, { method: "POST", json: { price: { value: price, per: "kg" } } })).card))}>{t("approve_send")}…</button>
        </div>
      )}
      {chain && <ol className="mt-2 space-y-1 text-sm">{chain.map((c) => <li key={c.id}>v{c.version} · {c.from_name} → {c.to_name}: {kg(c.quantity_g)} @ {rupees(c.price_paise_per_kg)} · <b>{c.status}</b></li>)}</ol>}
      {card && <div className="mt-2"><ApprovalCard card={card} onDone={onChanged} /></div>}
      {queued && <p className="mt-2 rounded-xl bg-leaf-100 p-2 text-sm font-semibold text-leaf-900" role="status">{t("approval_at_top")}</p>}
      {err && <p className="text-alert-700" role="alert">{err}</p>}
    </article>
  );
}

export function OfferFromMe({ o, onChanged }: { o: any; onChanged: () => void }) {
  const { t } = useApp();
  const [err, setErr] = useState<string | null>(null);
  return (
    <article className="rounded-2xl border border-soil-100 bg-white p-3">
      <b>{o.to_name} (@{o.to_handle})</b> · v{o.version} · <span className="font-semibold">{o.status}</span>
      <p>{o.listing?.commodity} · {kg(o.quantity_g)} · {rupees(o.price_paise_per_kg)} {t("per_kg")} · {rupees(o.total_paise)}</p>
      {o.status === "OPEN" && <button className="min-h-12 rounded-xl border border-soil-700 px-4" onClick={async () => { try { await api(`/api/offers/${o.id}/withdraw`, { method: "POST" }); onChanged(); } catch { setErr(t("error")); } }}>{t("withdraw")}</button>}
      {err && <p className="text-alert-700">{err}</p>}
    </article>
  );
}

export function TradeCard({ v, onChanged }: { v: any; onChanged: () => void }) {
  const { t } = useApp();
  const [share, setShare] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (path: string, body?: unknown) => {
    setBusy(true); setMsg(null);
    try { await api(`/api/trades/${v.id}/${path}`, { method: "POST", json: body ?? {} }); onChanged(); }
    catch (e) { setMsg(e instanceof ApiError ? (e.code === "TERMS_CHANGED" ? "The terms changed. Reload." : e.code === "CONTACT_CHANGED" ? "Your phone number changed. Tick the box again." : e.message) : t("error")); }
    finally { setBusy(false); }
  };
  const tm = v.terms;
  return (
    <article className="rounded-2xl border-2 border-sun-500 bg-white p-3" data-testid="trade-card" data-status={v.status}>
      <h4 className="font-bold">{t("trade")}: {tm.commodity}</h4>
      <p>{kg(tm.quantity_g)} · {rupees(tm.price_paise_per_kg)} {t("per_kg")} · <b className="text-lg">{rupees(tm.total_paise)}</b></p>
      <p className="text-sm">{t("seller")} @{tm.seller_handle} · {t("buyer")} @{tm.buyer_handle} · {v.counterparty.display_name}</p>
      <p className="text-xs text-soil-700">{t("no_payment")}</p>
      {v.status === "PENDING" && !v.approved_by_me && v.my_phone && (
        <label className="mt-2 flex min-h-12 items-start gap-3 rounded-xl bg-leaf-50 p-2"><input type="checkbox" className="mt-1 h-6 w-6" checked={share} onChange={(e) => setShare(e.target.checked)} />
          <span>{t("share_phone")}: <b>{v.my_phone}</b></span></label>
      )}
      {v.status === "PENDING" && !v.approved_by_me && (
        <div className="mt-2 grid grid-cols-2 gap-2">
          <button data-testid="trade-approve" disabled={busy} className="min-h-14 rounded-xl bg-leaf-700 text-lg font-bold text-white" onClick={() => act("approve", { terms_hash: v.terms_hash, share_contact: share, shown_phone_hash: share ? v.my_phone_hash : null })}>✔ {t("approve")}</button>
          <button disabled={busy} className="min-h-14 rounded-xl border-2 border-alert-700 text-lg font-bold text-alert-700" onClick={() => act("reject")}>✖ {t("reject")}</button>
        </div>
      )}
      {v.status === "PENDING" && v.approved_by_me && <p className="mt-2 font-semibold">⏳ {t("waiting_other")} <button className="ml-2 min-h-12 underline" onClick={() => act("cancel")}>{t("cancel_trade")}</button></p>}
      {v.status === "COMMITTED" && <div className="mt-2 space-y-1"><p className="font-semibold text-leaf-900">✔ {t("deal_done_view")}</p>{v.receipt_id && <ReceiptLink data={{ receipt_id: v.receipt_id, receipt_no: v.receipt_no }} />}</div>}
      {(v.status === "CANCELLED" || v.status === "EXPIRED") && <p className="mt-2 text-alert-700">{v.status}: {v.cancel_reason}</p>}
      {msg && <p className="text-alert-700" role="alert">{msg}</p>}
    </article>
  );
}
