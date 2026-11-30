import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { usePlayer } from "../audio";
import { kg, rupees, useApp } from "../ctx";

/** The approval card is the only place a gated action is confirmed: exact terms, one explicit tap (R-UI-03.3, R-AGT-06). */
export default function ApprovalCard({ card, onDone }: { card: any; onDone?: (out: any) => void }) {
  const { t, lang } = useApp();
  const pid = card.data.pending_id;
  const [d, setD] = useState<any>(card.data);
  const [ack, setAck] = useState(false);
  const [share, setShare] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);
  const player = usePlayer(lang);

  useEffect(() => { api<any>(`/api/approvals/${pid}/card`).then((c) => setD(c.data)).catch(() => undefined); }, [pid]);

  const s = d.summary ?? {};
  const warn = d.warning?.code === "out_of_band";
  const noRef = d.warning?.code === "no_reference";
  const status: string = result ? "EXECUTED" : d.status;

  const readAloud = useCallback(async () => {
    if (player.speaking) { player.stop(); return; }
    try {
      const blob = await api<Blob>(`/api/approvals/${pid}/speech`, { method: "POST" });
      const a = new Audio(URL.createObjectURL(blob));
      void a.play();
    } catch { /* voice not ready: the card text is the fallback */ }
  }, [pid, player]);

  const decide = async (decision: "approve" | "reject") => {
    setBusy(true); setMsg(null);
    try {
      const out = await api<any>(`/api/approvals/${pid}/decision`, { method: "POST", headers: { "Idempotency-Key": pid },
        json: { decision, args_hash: d.args_hash, acknowledge_price_warning: ack, share_contact: share, shown_phone_hash: share ? d.contact?.phone_hash : null } });
      setResult(out);
      if (out.confirmation?.id) void player.play([{ id: out.confirmation.id, text: out.confirmation.text }]);
      onDone?.(out);
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setMsg(code === "TERMS_CHANGED" ? "⚠ The terms changed. Please ask again to see the new terms."
        : code === "CONTACT_CHANGED" ? "⚠ Your phone number changed. Tick the box again to share the number now shown."
        : code === "PRECONDITION_FAILED" ? "⚠ " + (e as ApiError).message : code === "EXPIRED" ? "⚠ This approval expired. Ask again." : t("error"));
      if (code === "CONTACT_CHANGED") { const cur = (e as ApiError).extra as any; setD({ ...d, contact: { ...d.contact, phone: cur.current_phone, phone_hash: cur.current_hash } }); setShare(false); }
    } finally { setBusy(false); }
  };

  return (
    <article className="rounded-2xl border-2 border-sun-500 bg-white p-4 shadow" aria-label={t("approval_title")} data-testid="approval-card" data-status={status}>
      <h3 className="text-lg font-bold text-leaf-900">✋ {t("approval_title")}</h3>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base">
        {s.kind === "listing" && <>
          <dt>{t("commodity")}</dt><dd className="font-semibold">{s.commodity}{s.variety ? ` (${s.variety})` : ""}</dd>
          <dt>{t("qty")}</dt><dd className="font-semibold">{kg(s.quantity_g)}</dd>
          <dt>{t("price")}</dt><dd className="font-semibold">{rupees(s.price_paise_per_kg)} {t("per_kg")}</dd>
          <dt>{t("total")}</dt><dd className="text-xl font-bold">{rupees(s.total_paise)}</dd>
          <dt>{t("place")}</dt><dd>{s.district}, {s.state}</dd>
        </>}
        {s.kind === "requirement" && <>
          <dt>{t("commodity")}</dt><dd className="font-semibold">{s.commodity}</dd><dt>{t("qty")}</dt><dd className="font-semibold">{kg(s.quantity_g)}</dd>
        </>}
        {s.kind === "offer" && <>
          <dt>{t("commodity")}</dt><dd className="font-semibold">{s.commodity}</dd>
          <dt>{t("qty")}</dt><dd className="font-semibold">{kg(s.quantity_g)}</dd>
          <dt>{t("price")}</dt><dd className="font-semibold">{rupees(s.price_paise_per_kg)} {t("per_kg")}</dd>
          <dt>{t("total")}</dt><dd className="text-xl font-bold">{rupees(s.total_paise)}</dd>
          <dt>{s.counter ? t("counter") : t("new_offer")}</dt><dd>→ {s.to?.display_name} (@{s.to?.handle})</dd>
        </>}
        {s.kind === "trade" && <>
          <dt>{t("commodity")}</dt><dd className="font-semibold">{s.terms.commodity}</dd>
          <dt>{t("qty")}</dt><dd className="font-semibold">{kg(s.terms.quantity_g)}</dd>
          <dt>{t("price")}</dt><dd className="font-semibold">{rupees(s.terms.price_paise_per_kg)} {t("per_kg")}</dd>
          <dt>{t("total")}</dt><dd className="text-xl font-bold">{rupees(s.terms.total_paise)}</dd>
          <dt>{t("seller")}</dt><dd>@{s.terms.seller_handle}</dd><dt>{t("buyer")}</dt><dd>@{s.terms.buyer_handle}</dd>
          <dt>{t("trade")}</dt><dd>{s.counterparty.display_name} (@{s.counterparty.handle}) · {s.counterparty.district}</dd>
        </>}
      </dl>
      {s.kind === "trade" && <p className="mt-1 text-xs text-soil-700">{t("no_payment")}</p>}
      {warn && <p className="mt-2 rounded-xl bg-red-50 p-2 font-semibold text-alert-700" role="alert">⚠ {t("price_warning")} ({rupees(d.warning.reference_paise_per_kg)} {t("per_kg")})</p>}
      {noRef && <p className="mt-2 rounded-xl bg-amber-50 p-2 text-sun-600">{t("no_reference")}</p>}
      {warn && status === "PENDING" && (
        <label className="mt-2 flex min-h-12 items-center gap-3"><input type="checkbox" className="h-6 w-6" checked={ack} onChange={(e) => setAck(e.target.checked)} />{t("needs_ack")}</label>
      )}
      {s.kind === "trade" && d.contact?.has_phone && status === "PENDING" && (
        <label className="mt-2 flex min-h-12 items-start gap-3 rounded-xl bg-leaf-50 p-2">
          <input type="checkbox" className="mt-1 h-6 w-6" checked={share} onChange={(e) => setShare(e.target.checked)} />
          <span>{t("share_phone")}: <b>{d.contact.phone}</b><br /><span className="text-xs text-soil-700">{t("note_unverified")}</span></span>
        </label>
      )}
      {status === "PENDING" && (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <button disabled={busy || (warn && !ack)} onClick={() => decide("approve")} className="min-h-14 rounded-xl bg-leaf-700 text-lg font-bold text-white disabled:opacity-50">✔ {t("approve")}</button>
          <button disabled={busy} onClick={() => decide("reject")} className="min-h-14 rounded-xl border-2 border-alert-700 text-lg font-bold text-alert-700 disabled:opacity-50">✖ {t("reject")}</button>
          <button onClick={readAloud} className="col-span-2 min-h-12 rounded-xl border border-leaf-600 text-leaf-700">🔊 {t("speak")}</button>
        </div>
      )}
      {status === "EXECUTED" && <p className="mt-3 rounded-xl bg-leaf-100 p-3 font-semibold text-leaf-900" role="status">✔ {result?.confirmation?.text ?? t("approve")}</p>}
      {status === "REJECTED" && <p className="mt-3 text-soil-700">✖ {t("reject")}</p>}
      {(status === "SUPERSEDED" || status === "EXPIRED" || status === "FAILED") && <p className="mt-3 rounded-xl bg-amber-50 p-3 text-sun-600" role="status">⚠ The terms changed or this expired. Ask again to see a new card.</p>}
      {msg && <p className="mt-2 text-alert-700" role="alert">{msg}</p>}
    </article>
  );
}
