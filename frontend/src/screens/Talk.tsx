import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { micSupport, usePlayer, useRecorder } from "../audio";
import LangScope from "../components/LangScope";
import MessageBubble from "../components/MessageBubble";
import { useApp } from "../ctx";
import type { ChatMsg, TurnOut } from "../types";

type Phase = "idle" | "listening" | "processing" | "speaking";
interface Transcript { text: string; usable: boolean; script_ok: boolean; avg_logprob: number; needs_confirmation?: boolean }

/** Talk: one scroll region for the conversation, one fixed composer below it. Nothing overlaps (MV-06). */
export default function Talk() {
  const { lang, t, me, readiness, takeAnnouncements, announceTick, refreshInbox } = useApp();
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [conv, setConv] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [slow, setSlow] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [steps, setSteps] = useState<Record<string, boolean>>({});
  const player = usePlayer(lang);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const convRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  convRef.current = conv;

  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs, busy]);
  useEffect(() => {
    if (!busy) { setSlow(false); return; }
    const id = window.setTimeout(() => setSlow(true), 6000);
    return () => window.clearTimeout(id);
  }, [busy]);

  useEffect(() => {
    const items = takeAnnouncements();
    if (!items.length) return;
    setMsgs((m) => [...m, ...items.map((r) => ({ id: r.id, role: "assistant" as const, text: r.text, cards: r.cards, hasSpeech: r.has_speech, lang }))]);
    void player.play(items.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
  }, [announceTick]); // eslint-disable-line react-hooks/exhaustive-deps

  const focusInput = useCallback(() => { window.setTimeout(() => { inputRef.current?.focus(); inputRef.current?.select(); }, 0); }, []);

  const cancelRequest = useCallback(() => { abortRef.current?.abort(); }, []);

  const sendTurn = useCallback(async (q: string, source: "voice" | "text", lowConf = false) => {
    const clean = q.trim();
    if (!clean) return;
    player.stop();
    setNotice(null);
    setMsgs((m) => [...m, { id: "u" + Date.now(), role: "user", text: clean, source, lang }]);
    setText("");
    setBusy(true);
    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      const out = await api<TurnOut>("/api/agent/turn", { method: "POST", signal: ctl.signal, json: { text: clean, language: lang, conversation_id: convRef.current, source, asr_low_confidence: lowConf } });
      setConv(out.conversation_id);
      const rs: ChatMsg[] = out.replies.map((r, i) => ({ id: r.id, role: "assistant", text: r.text, cards: r.cards, hasSpeech: r.has_speech, lang, turn: i === 0 ? { planner: out.planner, trace: out.trace } : undefined, confirm: out.confirm_numbers }));
      setMsgs((m) => [...m, ...rs]);
      void player.play(out.replies.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
    } catch (e) {
      if (ctl.signal.aborted) { setText(clean); setNotice(t("cancel_request")); focusInput(); }
      else {
        const code = e instanceof ApiError ? e.code : "";
        setNotice(code === "RATE_LIMITED" ? t("error") + " (rate limit)" : e instanceof ApiError && e.status === 0 ? t("offline") : t("error"));
        setText(clean);
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }, [lang, player, t, focusInput]);

  const onAudio = useCallback(async (blob: Blob) => {
    setBusy(true);
    setTranscribing(true);
    setNotice(null);
    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      const fd = new FormData();
      const ext = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
      fd.append("audio", blob, `speech.${ext}`);
      fd.append("language", lang);
      const r = await api<Transcript>("/api/voice/transcribe", { method: "POST", body: fd, signal: ctl.signal });
      setBusy(false);
      setTranscribing(false);
      abortRef.current = null;
      if (!r.usable || !r.text || !r.script_ok) {
        // Nothing is sent to the agent. The words (if any) go to the edit box, focused, with a localized prompt to retry (MV-01, MV-13).
        setText(r.text ?? "");
        setNotice(t("unclear_speech"));
        focusInput();
        return;
      }
      if (r.needs_confirmation) {
        // the recognizer was unsure: show the words and let the person fix and send them (nothing is acted on yet)
        setText(r.text);
        setNotice(t("check_heard"));
        focusInput();
        return;
      }
      await sendTurn(r.text, "voice", r.avg_logprob < -1.0);
    } catch (e) {
      setBusy(false);
      setTranscribing(false);
      abortRef.current = null;
      if (ctl.signal.aborted) setNotice(t("cancel_request"));
      else if (e instanceof ApiError && e.code === "ASR_NOT_READY") setNotice(t("asr_missing"));
      else if (e instanceof ApiError && e.code === "RATE_LIMITED") setNotice(t("error") + " (rate limit)");
      else setNotice(t("error"));
    }
  }, [lang, sendTurn, t, focusInput]);

  const rec = useRecorder(me.authenticated ? 30 : 15, onAudio);
  const phase: Phase = rec.recording ? "listening" : busy ? "processing" : player.speaking ? "speaking" : "idle";
  const allReady = !!readiness && readiness.llm.state === "ready" && (readiness.asr.by_lang?.[lang] ?? readiness.asr.state) === "ready" && (readiness.tts?.[lang] ?? "ready") === "ready" && readiness.market.state === "ready";
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  const idleLabel = `${cap(allReady ? t("ready") : t("preparing"))} · ${t("mic_idle")}`;
  const label = phase === "listening" ? t("mic_listening") : phase === "processing" ? (slow ? t("still_working") : t("mic_processing")) : phase === "speaking" ? t("mic_speaking") : idleLabel;
  const icon = phase === "listening" ? "■" : phase === "processing" ? "…" : phase === "speaking" ? "♪" : "🎤";
  const color = phase === "listening" ? "bg-alert-700" : phase === "processing" ? "bg-sun-600" : phase === "speaking" ? "bg-leaf-900" : "";
  const micErr = rec.error ?? (micSupport() !== "ok" ? micSupport() : null);
  const errText = micErr === "denied" ? t("mic_denied") : micErr === "insecure" ? t("mic_insecure") : micErr === "unsupported" ? t("mic_unsupported") : null;
  const asrMissing = readiness && (readiness.asr.by_lang?.[lang] ?? readiness.asr.state) === "missing";
  const warming = readiness && readiness.llm.state === "warming";

  const onMic = () => {
    if (phase === "listening") rec.stop();
    else if (phase === "speaking") player.stop();
    else if (phase === "idle") void rec.start();
  };

  const toggleListen = (m: ChatMsg) => {
    if (player.activeId === m.id) player.stop();
    else void player.play([{ id: m.id, text: m.text }]);
  };

  return (
    <section className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3" aria-live="polite" data-testid="conversation">
        {msgs.length === 0 && (
          <div className="card fade-in p-4 text-center">
            <p className="text-lg font-bold text-leaf-900">{t("tagline")}</p>
            <p className="mt-2 text-sm font-semibold text-soil-700">{t("suggestions")}</p>
            <div className="mt-2 flex flex-col gap-2">
              {(["chip_price", "chip_sell", "chip_buy"] as const).map((k) => (
                <button key={k} className="chip" onClick={() => void sendTurn(t(k), "text")}>{t(k)}</button>
              ))}
            </div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <LangScope lang={m.lang ?? lang}>
              <MessageBubble m={m} activeId={player.activeId} stepsOpen={!!steps[m.id]} onToggleListen={toggleListen}
                onToggleSteps={(id) => setSteps((s) => ({ ...s, [id]: !s[id] }))} onEdit={(x) => { setText(x); focusInput(); }} onChanged={refreshInbox} />
            </LangScope>
          </div>
        ))}
        {busy && (
          <div className="bubble-bot fade-in flex w-fit items-center gap-3 p-3" role="status" aria-label={t("typing")}>
            <span className="dots"><span /><span /><span /></span>
            {slow && <button className="min-h-12 rounded-lg px-2 text-sm underline" onClick={cancelRequest}>{t("cancel_request")}</button>}
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="shrink-0 border-t border-leaf-100 bg-white px-3 pb-2 pt-2">
        <p className="mb-1 truncate text-center text-sm font-semibold" role="status">{label}</p>
        {errText && <p className="mb-1 text-center text-sm text-alert-700" role="alert">{errText}</p>}
        {asrMissing && !errText && <p className="mb-1 text-center text-sm text-sun-600">{t("asr_missing")}</p>}
        {transcribing && lang !== "en" && <p className="mb-1 text-center text-xs text-soil-700">{t("asr_slow")}</p>}
        {warming && !notice && <p className="mb-1 text-center text-xs text-sun-600">{t("preparing_assistant")}</p>}
        {notice && <p className="mb-1 text-center text-sm text-alert-700" role="alert">{notice}</p>}
        {player.note === "browser" && <p className="mb-1 text-center text-xs text-soil-700">Browser voice used (no neural voice installed for this language).</p>}
        <div className="flex items-center gap-2">
          <button onClick={onMic} disabled={phase === "processing"} aria-label={label}
            className={`mic flex h-16 w-16 shrink-0 items-center justify-center rounded-full text-3xl text-white disabled:opacity-80 ${color} ${phase === "listening" ? "pulse" : ""}`}>
            <span aria-hidden="true">{icon}</span>
          </button>
          <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void sendTurn(text, "text"); }}>
            <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("type_placeholder")} aria-label={t("type_placeholder")} lang={lang}
              className="min-h-12 min-w-0 flex-1 rounded-full border border-leaf-100 bg-soil-50 px-4" />
            <button type="submit" disabled={busy || !text.trim()} className="min-h-12 shrink-0 rounded-full bg-leaf-700 px-4 font-semibold text-white disabled:opacity-50">{t("send")}</button>
          </form>
        </div>
      </div>
    </section>
  );
}
