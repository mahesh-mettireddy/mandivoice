import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { HistoryCard } from "../components/DealCards";
import { kg, rupees, useApp } from "../ctx";

export function ReceiptView({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useApp();
  const [r, setR] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<any>(`/api/receipts/${id}`).then(setR).catch((e) => setErr(e instanceof ApiError ? e.message : t("error"))); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <p className="text-alert-700" role="alert">{err}</p>;
  if (!r) return <p>{t("loading")}</p>;
  const tm = r.terms;
  return (
    <article className="rounded-2xl border-2 border-leaf-700 bg-white p-4 print:border-0" id="receipt">
      <h3 className="text-xl font-bold">{t("receipt")} · {t("receipt_no")} {r.receipt_no}</h3>
      <p className="text-sm text-soil-700">{r.committed_at}</p>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt>{t("commodity")}</dt><dd className="font-semibold">{tm.commodity}</dd>
        <dt>{t("qty")}</dt><dd className="font-semibold">{kg(tm.quantity_g)}</dd>
        <dt>{t("price")}</dt><dd className="font-semibold">{rupees(tm.price_paise_per_kg)} {t("per_kg")}</dd>
        <dt>{t("total")}</dt><dd className="text-xl font-bold">{rupees(tm.total_paise)}</dd>
        <dt>{t("seller")}</dt><dd>@{tm.seller_handle}</dd><dt>{t("buyer")}</dt><dd>@{tm.buyer_handle}</dd>
        <dt>{t("trade")}</dt><dd>{r.counterparty.display_name} (@{r.counterparty.handle}) · {r.counterparty.district}</dd>
      </dl>
      <p className="mt-2 rounded-xl bg-leaf-50 p-2">{r.counterparty_phone ? <>📞 {t("contact_shared")} {r.counterparty.display_name}: <b>{r.counterparty_phone}</b><br /><span className="text-xs">{r.unverified_note}</span></> : t("contact_none")}</p>
      <p className="mt-2 text-xs text-soil-700">{r.disclaimer}</p>
      <p className="break-all text-[10px] text-soil-700">hash {r.terms_hash}</p>
      <div className="mt-3 flex gap-2 print:hidden">
        <button className="min-h-12 rounded-xl bg-leaf-700 px-4 font-semibold text-white" onClick={() => window.print()}>🖨 {t("print")}</button>
        <button className="min-h-12 rounded-xl border border-leaf-600 px-4" onClick={onClose}>{t("close")}</button>
      </div>
    </article>
  );
}

export default function History() {
  const { t, me, go } = useApp();
  const [trades, setTrades] = useState<any[] | null>(null);
  const [rid, setRid] = useState<string | null>(null);
  useEffect(() => { if (me.authenticated) api<any>("/api/history").then((r) => setTrades(r.trades)).catch(() => setTrades([])); }, [me.authenticated]);
  useEffect(() => { const h = (e: Event) => setRid((e as CustomEvent).detail); window.addEventListener("open-receipt", h); return () => window.removeEventListener("open-receipt", h); }, []);
  if (!me.authenticated) return <section className="px-3 py-6 text-center"><button className="min-h-14 rounded-xl bg-leaf-700 px-6 text-lg font-bold text-white" onClick={() => go("account")}>{t("sign_in")}</button></section>;
  return (
    <section className="mx-auto max-w-3xl space-y-3 px-3 pb-6 pt-3">
      <h2 className="text-xl font-bold">{t("history_title")}</h2>
      {rid && <ReceiptView id={rid} onClose={() => setRid(null)} />}
      {trades === null ? <p>{t("loading")}</p> : trades.length === 0 ? <p className="text-soil-700">{t("nothing_yet")}</p> : <HistoryCard data={{ trades }} />}
    </section>
  );
}
