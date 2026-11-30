import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { usePlayer } from "../audio";
import { kg, rupees, useApp } from "../ctx";
import { ui } from "../i18n_ui";

function Seal({ label, on }: { label: string; on: boolean }) {
  return (
    <span className="seal" data-on={on ? "1" : undefined}>
      <span className="seal-ring" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          {on ? <path d="M5 12.5l4.2 4.2L19 7" /> : <><rect x="5" y="10" width="14" height="10" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3" /></>}
        </svg>
      </span>
      <span className="seal-label">{label}</span>
    </span>
  );
}

/** The approval card is the only place a gated action is confirmed: exact terms, one explicit tap (R-UI-03.3, R-AGT-06). */
export default function ApprovalCard({ card, onDone }: { card: any; onDone?: (out: any) => void }) {
  const { t, lang } = useApp();
  const u = (k: Parameters<typeof ui>[1]) => ui(lang, k);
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
  const status: string = result?.status ?? d.status;
  const terms = s.kind === "trade" ? s.terms : s;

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
      setMsg(code === "TERMS_CHANGED" ? "The terms changed. Please ask again to see the new terms."
        : code === "CONTACT_CHANGED" ? "Your phone number changed. Tick the box again to share the number now shown."
        : code === "PRECONDITION_FAILED" ? (e as ApiError).message : code === "EXPIRED" ? "This approval expired. Ask again." : t("error"));
      if (code === "CONTACT_CHANGED") { const cur = (e as ApiError).extra as any; setD({ ...d, contact: { ...d.contact, phone: cur.current_phone, phone_hash: cur.current_hash } }); setShare(false); }
    } finally { setBusy(false); }
  };

  const title = s.kind === "listing" ? t("approve_publish") : s.kind === "offer" ? (s.counter ? t("counter") : t("new_offer")) : s.kind === "trade" ? t("trade") : s.kind === "requirement" ? t("my_requirements") : t("approval_title");

  return (
    <article className="ticket approval-ticket" aria-label={t("approval_title")} data-testid="approval-card" data-status={status}>
      <div className="ticket-top">
        <div className="min-w-0">
          <p className="ticket-kicker">{s.kind === "trade" ? u("two_key") : t("approval_title")}</p>
          <h3 className="ticket-title">{title}</h3>
        </div>
     </div>

      {(s.kind === "listing" || s.kind === "offer" || s.kind === "trade" || s.kind === "requirement") && (
        <div className="terms">
          <div className="term term-wide"><small>{t("commodity")}</small><b>{terms.commodity}{s.variety ? ` (${s.variety})` : ""}</b></div>
          <div className="term"><small>{t("qty")}</small><b>{kg(terms.quantity_g)}</b></div>
          {terms.price_paise_per_kg != null && <div className="term"><small>{t("price")}</small><b>{rupees(terms.price_paise_per_kg)} <i>{t("per_kg")}</i></b></div>}
          {terms.total_paise != null && <div className="term term-total"><small>{t("total")}</small><b>{rupees(terms.total_paise)}</b></div>}
          {s.kind === "listing" && <div className="term term-wide"><small>{t("place")}</small><b>{s.district}, {s.state}</b></div>}
          {s.kind === "offer" && <div className="term term-wide"><small>{s.counter ? t("counter") : t("new_offer")}</small><b>→ {s.to?.display_name} <i>@{s.to?.handle}</i></b></div>}
          {s.kind === "trade" && <>
            <div className="term"><small>{t("seller")}</small><b>@{s.terms.seller_handle}</b></div>
            <div className="term"><small>{t("buyer")}</small><b>@{s.terms.buyer_handle}</b></div>
            <div className="term term-wide"><small>{t("trade")}</small><b>{s.counterparty.display_name} <i>@{s.counterparty.handle} · {s.counterparty.district}</i></b></div>
          </>}
        </div>
      )}

      {s.kind === "trade" && <p className="ticket-note">{t("no_payment")}</p>}
      {warn && <p className="notice notice-warn" role="alert">{t("price_warning")} ({rupees(d.warning.reference_paise_per_kg)} {t("per_kg")})</p>}
      {noRef && <p className="notice">{t("no_reference")}</p>}
      {warn && status === "PENDING" && (
        <label className="check-row"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /><span>{t("needs_ack")}</span></label>
      )}
      {s.kind === "trade" && d.contact?.has_phone && status === "PENDING" && (
        <label className="check-row check-soft">
          <input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} />
          <span>{t("share_phone")}: <b>{d.contact.phone}</b><br /><small>{t("note_unverified")}</small></span>
        </label>
      )}

      <div className="ticket-perforation" aria-hidden="true" />
      <div className="seals">
        <Seal label={u("key_you")} on={status === "EXECUTED"} />
        {s.kind === "trade" && <Seal label={u("key_other")} on={false} />}
      </div>

      {status === "PENDING" && (
        <div className="approve-row">
          <button data-testid="approve" disabled={busy || (warn && !ack)} onClick={() => decide("approve")} className="btn btn-approve">
            <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12.5l4.2 4.2L19 7" /></svg>
            {t("approve")}
          </button>
          <button data-testid="reject" disabled={busy} onClick={() => decide("reject")} className="btn btn-ghost-danger">{t("reject")}</button>
          <button onClick={readAloud} className="btn btn-quiet">{t("speak")}</button>
        </div>
      )}
      {status === "EXECUTED" && <p className="notice notice-ok stamp-in" role="status">{result?.confirmation?.text ?? t("approve")}</p>}
      {status === "FAILED" && result?.error && <p className="notice notice-warn" role="alert">{t("error")}</p>}
      {status === "REJECTED" && <p className="notice" role="status" data-testid="rejected-note">{t("reject")}</p>}
      {(status === "SUPERSEDED" || status === "EXPIRED" || (status === "FAILED" && !result)) && <p className="notice notice-warn" role="status">The terms changed or this expired. Ask again to see a new card.</p>}
      {msg && <p className="notice notice-warn" role="alert">{msg}</p>}
    </article>
  );
}
