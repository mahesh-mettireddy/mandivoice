import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { micSupport, usePlayer, useRecorder } from "../audio";
import CardView from "../components/CardView";
import { useApp } from "../ctx";
import type { ChatMsg, TurnOut } from "../types";

type Phase = "idle" | "listening" | "processing" | "speaking";

export default function Talk() {
  const { lang, t, me, readiness, takeAnnouncements, announceTick, refreshInbox } = useApp();
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [conv, setConv] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [slow, setSlow] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [steps, setSteps] = useState<Record<string, boolean>>({});
  const player = usePlayer(lang);
  const endRef = useRef<HTMLDivElement>(null);
  const convRef = useRef<string | null>(null);
  convRef.current = conv;

  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs, busy]);
  useEffect(() => {
    if (!busy) { setSlow(false); return; }
    const id = window.setTimeout(() => setSlow(true), 5000);
    return () => window.clearTimeout(id);
  }, [busy]);

  useEffect(() => {
    const items = takeAnnouncements();
    if (!items.length) return;
    setMsgs((m) => [...m, ...items.map((r) => ({ id: r.id, role: "assistant" as const, text: r.text, cards: r.cards, hasSpeech: r.has_speech }))]);
    void player.play(items.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
  }, [announceTick]); // eslint-disable-line react-hooks/exhaustive-deps

  const sendTurn = useCallback(async (q: string, source: "voice" | "text", lowConf = false) => {
    const clean = q.trim();
    if (!clean) return;
    player.stop();
    setNotice(null);
    setMsgs((m) => [...m, { id: "u" + Date.now(), role: "user", text: clean, source }]);
    setText("");
    setBusy(true);
    try {
      const out = await api<TurnOut>("/api/agent/turn", { method: "POST", json: { text: clean, language: lang, conversation_id: convRef.current, source, asr_low_confidence: lowConf } });
      setConv(out.conversation_id);
      const rs: ChatMsg[] = out.replies.map((r, i) => ({ id: r.id, role: "assistant", text: r.text, cards: r.cards, hasSpeech: r.has_speech, turn: i === 0 ? { planner: out.planner, trace: out.trace } : undefined, confirm: out.confirm_numbers }));
      setMsgs((m) => [...m, ...rs]);
      void player.play(out.replies.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setNotice(code === "RATE_LIMITED" ? t("error") + " (rate limit)" : e instanceof ApiError && e.status === 0 ? t("offline") : t("error"));
    } finally {
      setBusy(false);
    }
  }, [lang, player, t]);

  const onAudio = useCallback(async (blob: Blob) => {
    setBusy(true);
    setNotice(null);
    try {
      const fd = new FormData();
      const ext = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
      fd.append("audio", blob, `speech.${ext}`);
      fd.append("language", lang);
      const r = await api<{ text: string; script_ok: boolean; avg_logprob: number }>("/api/voice/transcribe", { method: "POST", body: fd });
      setBusy(false);
      if (!r.text || !r.script_ok) {
        setText(r.text ?? "");
        setNotice(`${t("heard")}: “${r.text || "…"}”`);
        return;
      }
      await sendTurn(r.text, "voice", r.avg_logprob < -1.0);
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.code === "ASR_NOT_READY") setNotice(t("asr_missing"));
      else if (e instanceof ApiError && e.code === "RATE_LIMITED") setNotice(t("error") + " (rate limit)");
      else setNotice(t("error"));
    }
  }, [lang, sendTurn, t]);

  const rec = useRecorder(me.authenticated ? 30 : 15, onAudio);
  const phase: Phase = rec.recording ? "listening" : busy ? "processing" : player.speaking ? "speaking" : "idle";
  const label = phase === "listening" ? t("mic_listening") : phase === "processing" ? (slow ? t("still_working") : t("mic_processing")) : phase === "speaking" ? t("mic_speaking") : t("mic_idle");
  const icon = phase === "listening" ? "■" : phase === "processing" ? "…" : phase === "speaking" ? "♪" : "🎤";
  const color = phase === "listening" ? "bg-alert-700" : phase === "processing" ? "bg-sun-600" : phase === "speaking" ? "bg-leaf-900" : "bg-leaf-600";
  const micErr = rec.error ?? (micSupport() !== "ok" ? micSupport() : null);
  const errText = micErr === "denied" ? t("mic_denied") : micErr === "insecure" ? t("mic_insecure") : micErr === "unsupported" ? t("mic_unsupported") : null;
  const asrMissing = readiness && readiness.asr.state === "missing";

  const onMic = () => {
    if (phase === "listening") rec.stop();
    else if (phase === "speaking") player.stop();
    else if (phase === "idle") void rec.start();
  };

  return (
    <section className="mx-auto flex max-w-3xl flex-col gap-3 px-3 pb-6">
      <div className="flex min-h-[40vh] flex-col gap-3 py-3" aria-live="polite">
        {msgs.length === 0 && (
          <div className="card fade-in p-5 text-center">
            <p className="text-5xl" aria-hidden="true">🎤</p>
            <p className="mt-2 text-xl font-bold text-leaf-900">{t("tagline")}</p>
            <p className="mt-3 text-sm font-semibold text-soil-700">{t("suggestions")}</p>
            <div className="mt-2 flex flex-col gap-2">
              {(["chip_price", "chip_sell", "chip_buy"] as const).map((k) => (
                <button key={k} className="chip" onClick={() => void sendTurn(t(k), "text")}>💬 {t(k)}</button>
              ))}
            </div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <div className={`fade-in max-w-[92%] p-3 ${m.role === "user" ? "bubble-user" : "bubble-bot"}`}>
              {m.role === "user" && m.source === "voice" && <div className="text-xs opacity-80">🎤 {t("heard")}</div>}
              <p className="whitespace-pre-wrap text-base">{m.text}</p>
              {m.role === "user" && (
                <button className="mt-1 min-h-12 rounded-lg px-2 text-sm underline" onClick={() => setText(m.text)}>{t("edit_resend")}</button>
              )}
              {m.cards?.map((c, i) => <div key={i} className="mt-2 text-ink"><CardView card={c} onChanged={refreshInbox} /></div>)}
              {m.role === "assistant" && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {m.hasSpeech && (
                    <button className="min-h-12 rounded-xl border border-leaf-600 px-3 text-leaf-700" onClick={() => (player.speaking ? player.stop() : void player.play([{ id: m.id, text: m.text }]))}>
                      {player.speaking ? "■ " + t("stop") : "🔊 " + t("speak")}
                    </button>
                  )}
                  {m.turn && (
                    <button className="min-h-12 rounded-xl px-3 text-sm text-soil-700 underline" onClick={() => setSteps((s) => ({ ...s, [m.id]: !s[m.id] }))} aria-expanded={!!steps[m.id]}>
                      {steps[m.id] ? t("hide_steps") : t("show_steps")}
                    </button>
                  )}
                </div>
              )}
              {steps[m.id] && m.turn && (
                <ol className="mt-2 space-y-1 rounded-xl bg-soil-50 p-2 text-xs text-ink">
                  {m.turn.planner.map((p) => <li key={"p" + p.step}>{t("step_planner")} {p.step}: {p.planner} → <b>{p.action}</b> ({p.goal}) · {p.ms} {t("ms")}</li>)}
                  {m.turn.trace.map((r, i) => <li key={"t" + i}>{t("step_tool")}: <b>{r.tool}</b> · {t("authz")}: {r.authz} · {r.status}{r.error_code ? ` (${r.error_code})` : ""} · {r.ms} {t("ms")}<br /><code className="break-all">{JSON.stringify(r.args)}</code></li>)}
                </ol>
              )}
              {m.confirm && m.confirm.length > 0 && <p className="mt-1 text-xs text-alert-700">⚠ {m.confirm.join(", ")}</p>}
            </div>
          </div>
        ))}
        {busy && <div className="bubble-bot fade-in w-fit p-3" role="status" aria-label={t("typing")}><span className="dots"><span /><span /><span /></span></div>}
        <div ref={endRef} />
      </div>

      <div className="card sticky bottom-20 z-10 p-3 backdrop-blur">
        <div className="flex flex-col items-center gap-2">
          <button onClick={onMic} disabled={phase === "processing"} aria-label={label}
            className={`mic flex h-28 w-28 items-center justify-center rounded-full text-5xl text-white disabled:opacity-80 ${phase === "idle" ? "" : color} ${phase === "listening" ? "pulse" : ""}`}>
            <span aria-hidden="true">{icon}</span>
          </button>
          <p className="text-center text-base font-semibold" role="status">{label}</p>
          {errText && <p className="text-center text-sm text-alert-700" role="alert">{errText}</p>}
          {asrMissing && !errText && <p className="text-center text-sm text-sun-600">{t("asr_missing")}</p>}
          {notice && <p className="text-center text-sm text-alert-700" role="alert">{notice}</p>}
          {player.note === "browser" && <p className="text-center text-xs text-soil-700">Browser voice used (no neural voice installed for this language).</p>}
        </div>
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); void sendTurn(text, "text"); }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t("type_placeholder")} aria-label={t("type_placeholder")} lang={lang}
            className="min-h-12 flex-1 rounded-full border border-leaf-100 bg-soil-50 px-4" />
          <button type="submit" disabled={busy || !text.trim()} className="min-h-12 min-w-24 rounded-full bg-leaf-700 px-5 font-semibold text-white disabled:opacity-50">{t("send")}</button>
        </form>
      </div>
    </section>
  );
}
