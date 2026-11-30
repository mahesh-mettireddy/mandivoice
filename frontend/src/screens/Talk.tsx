import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, requestTurn, type TurnActivity } from "../api";
import { micSupport, usePlayer, useRecorder } from "../audio";
import Icon from "../components/Icon";
import LangScope from "../components/LangScope";
import MessageBubble from "../components/MessageBubble";
import Pipeline from "../components/Pipeline";
import VoiceStage from "../components/VoiceStage";
import { ui } from "../i18n_ui";
import { useApp } from "../ctx";
import type { ChatMsg } from "../types";

type Phase = "idle" | "listening" | "processing" | "speaking";
interface Transcript { text: string; usable: boolean; script_ok: boolean; avg_logprob: number; needs_confirmation?: boolean }

/** Talk: one scroll region for the conversation, one fixed composer below it. Nothing overlaps (MV-06). */
export default function Talk({ active }: { active: boolean }) {
  const { lang, t, me, readiness, languages, takeAnnouncements, announceTick, refreshInbox } = useApp();
  const langStatus = languages.find((l) => l.code === lang)?.status;
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [conv, setConv] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [slow, setSlow] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [activity, setActivity] = useState<TurnActivity[]>([]);
  const [steps, setSteps] = useState<Record<string, boolean>>({});
  const player = usePlayer(lang);
  const activeRef = useRef(active);
  activeRef.current = active;
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const convRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  convRef.current = conv;

  useEffect(() => { if (active && (msgs.length || busy)) endRef.current?.scrollIntoView({ block: "nearest" }); }, [active, msgs, busy, slow]);
  useEffect(() => { if (!active) player.stop(); }, [active, player.stop]);
  useEffect(() => () => abortRef.current?.abort(), []);
  useEffect(() => {
    if (!busy) { setSlow(false); return; }
    const id = window.setTimeout(() => setSlow(true), 6000);
    return () => window.clearTimeout(id);
  }, [busy]);

  useEffect(() => {
    if (!active) return;
    const items = takeAnnouncements();
    if (!items.length) return;
    setMsgs((m) => [...m, ...items.map((r) => ({ id: r.id, role: "assistant" as const, text: r.text, cards: r.cards, hasSpeech: r.has_speech, lang }))]);
    void player.play(items.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
  }, [active, announceTick]); // eslint-disable-line react-hooks/exhaustive-deps

  const focusInput = useCallback(() => { window.setTimeout(() => { if (!activeRef.current) return; inputRef.current?.focus(); inputRef.current?.select(); }, 0); }, []);

  const cancelRequest = useCallback(() => { abortRef.current?.abort(); }, []);

  const sendTurn = useCallback(async (q: string, source: "voice" | "text", lowConf = false) => {
    const clean = q.trim();
    if (!clean || !activeRef.current || abortRef.current) return;
    player.stop();
    setActivity([]);
    setNotice(null);
    setMsgs((m) => [...m, { id: "u" + Date.now(), role: "user", text: clean, source, lang }]);
    setText("");
    setBusy(true);
    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      const out = await requestTurn({ text: clean, language: lang, conversation_id: convRef.current, source, asr_low_confidence: lowConf },
        ctl.signal, (event) => setActivity((previous) => [...previous, event]));
      setActivity((previous) => previous.some((event) => event.type === "tool_start") ? previous :
        out.trace.flatMap((entry): TurnActivity[] => [
          { type: "tool_start", tool: entry.tool, path: out.llm_available === false ? "fallback" : out.planner.find((step) => step.action === entry.tool)?.planner ?? "" },
          { type: "tool_end", tool: entry.tool, status: entry.status },
        ]));
      setConv(out.conversation_id);
      const rs: ChatMsg[] = out.replies.map((r, i) => ({ id: r.id, role: "assistant", text: r.text, cards: r.cards, hasSpeech: r.has_speech, lang, turn: i === 0 ? { planner: out.planner, trace: out.trace, voice: source === "voice" } : undefined, confirm: out.confirm_numbers }));
      setMsgs((m) => [...m, ...rs]);
      if (activeRef.current) void player.play(out.replies.filter((r) => r.has_speech).map((r) => ({ id: r.id, text: r.text })));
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
    if (!activeRef.current || abortRef.current) return;
    setBusy(true);
    setTranscribing(true);
    setActivity([]);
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
      if (activeRef.current) {
        await sendTurn(r.text, "voice", r.avg_logprob < -1.0);
      } else {
        setText(r.text);
      }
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
  useEffect(() => { if (!active) rec.discard(); }, [active, rec.discard]);
  const phase: Phase = rec.recording ? "listening" : busy ? "processing" : player.speaking ? "speaking" : "idle";
  const allReady = !!readiness && readiness.llm.state === "ready" && (readiness.asr.by_lang?.[lang] ?? readiness.asr.state) === "ready" && (readiness.tts?.[lang] ?? "ready") === "ready" && readiness.market.state === "ready";
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  const idleLabel = `${cap(allReady ? t("ready") : t("preparing"))} · ${t("mic_idle")}`;
  const label = phase === "listening" ? t("mic_listening") : phase === "processing" ? (slow ? t("still_working") : transcribing ? t("mic_processing") : t("typing")) : phase === "speaking" ? t("mic_speaking") : idleLabel;
  const icon = phase === "listening" ? "stop" : phase === "speaking" ? "speaking" : "talk";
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
    else void player.play([{ id: m.id, text: m.text, lang: m.lang }]);
  };

  const micRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (phase !== "listening") { micRef.current?.style.setProperty("--lvl", "0"); return; }
    let raf = 0;
    const tick = () => { micRef.current?.style.setProperty("--lvl", rec.level.current.toFixed(3)); raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [phase, rec.level]);
  const u = (k: Parameters<typeof ui>[1]) => ui(lang, k);
  const hood: { icon: string; title: Parameters<typeof ui>[1]; body: Parameters<typeof ui>[1] }[] = [
    { icon: "ear", title: "hood_asr", body: "hood_asr_d" },
    { icon: "chip", title: "hood_llm", body: "hood_llm_d" },
    { icon: "market", title: "hood_data", body: "hood_data_d" },
    { icon: "key", title: "hood_deal", body: "hood_deal_d" },
  ];

  return (
    <section className="talk-panel" aria-label={t("tab_talk")}>
      <div className="conversation" aria-live="polite" data-testid="conversation">
        {msgs.length === 0 && (
          <div className="welcome">
            <div className="stage">
              <div className="stage-copy">
                <p className="stage-kicker">{u("hero_kicker")}</p>
                <h2 className="stage-title">{u("hero_title")}</h2>
                <p className="stage-sub">{u("hero_sub")}</p>
              </div>
              {/* The orb is a large extra target for the microphone; the labelled mic button below stays the accessible control. */}
              <div className="stage-orb" aria-hidden="true" onClick={() => { if (phase !== "processing") onMic(); }} style={{ cursor: phase === "processing" ? "default" : "pointer" }}><VoiceStage phase={phase} level={rec.level} size={220} /></div>
            </div>
            <h3 className="starter-heading">{t("suggestions")}</h3>
            <div className="starter-grid">
              {(["chip_price", "chip_sell", "chip_buy"] as const).map((k, i) => (
                <button key={k} className="chip" data-kind={i} disabled={rec.recording || busy} onClick={() => void sendTurn(t(k), "text")} style={{ animationDelay: `${120 + i * 70}ms` }}>
                  <span className="starter-icon"><Icon name={i === 0 ? "market" : i === 1 ? "sprout" : "scale"} size={20} /></span>
                  <span>{t(k)}</span>
                  <Icon name="arrow" size={17} />
                </button>
              ))}
            </div>
            <h3 className="starter-heading">{u("hood_title")}</h3>
            <div className="hood-grid">
              {hood.map((h, i) => (
                <div key={h.title} className="hood-tile" style={{ animationDelay: `${300 + i * 80}ms` }}>
                  <span className="hood-icon"><Icon name={h.icon} size={20} /></span>
                  <b>{u(h.title)}</b>
                  <small>{u(h.body)}</small>
                </div>
              ))}
            </div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={m.role === "user" ? "msg-row msg-user" : "msg-row msg-bot"}>
            <LangScope lang={m.lang ?? lang}>
              <MessageBubble m={m} activeId={player.activeId} stepsOpen={!!steps[m.id]} onToggleListen={toggleListen}
                onToggleSteps={(id) => setSteps((s) => ({ ...s, [id]: !s[id] }))} onEdit={(x) => { setText(x); focusInput(); }} onChanged={refreshInbox} />
            </LangScope>
          </div>
        ))}
        {busy && (
          <div className="msg-row msg-bot">
            <div className="bubble-bot bubble-busy fade-in" role="status" aria-label={t("typing")}>
              <Pipeline live transcribing={transcribing} voice={transcribing || msgs.at(-1)?.source === "voice"} activity={activity} />
              <div className="busy-row">
                <span className="dots"><span /><span /><span /></span>
                <span className="busy-text">{transcribing ? t("mic_processing") : slow ? t("still_working") : t("typing")}</span>
                {slow && <button className="pill-btn pill-quiet" onClick={cancelRequest}>{t("cancel_request")}</button>}
              </div>
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="composer">
        <div className="composer-notes">
          {errText && <p className="note note-bad" role="alert">{errText}</p>}
          {asrMissing && !errText && <p className="note">{t("asr_missing")}</p>}
          {langStatus && langStatus !== "verified" && <p className="note">{t("experimental_notice")}</p>}
          {transcribing && lang !== "en" && <p className="note">{t("asr_slow")}</p>}
          {warming && !notice && <p className="note">{t("preparing_assistant")}</p>}
          {notice && <p className="note note-bad" role="alert">{notice}</p>}
          {player.note === "browser" && <p className="note">{t("browser_voice")}</p>}
        </div>
        <div className="composer-row">
          <button ref={micRef} onClick={onMic} disabled={phase === "processing"} aria-label={label} className="mic" data-phase={phase}>
            <span className="mic-ring" aria-hidden="true" />
            <span className="mic-ring mic-ring-2" aria-hidden="true" />
            <Icon name={icon} size={26} />
          </button>
          <div className="composer-main">
            <p className="composer-status" role="status" data-phase={phase}><span className="status-dot" aria-hidden="true" />{label}</p>
            <form className="composer-form" onSubmit={(e) => { e.preventDefault(); void sendTurn(text, "text"); }}>
              <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("type_short")} aria-label={t("type_placeholder")} lang={lang} maxLength={500}
                className="composer-input" />
              <button type="submit" disabled={busy || rec.recording || !text.trim()} className="send-button">
                <span className="send-text">{t("send")}</span>
                <Icon name="arrow" size={18} />
              </button>
            </form>
          </div>
        </div>
      </div>
    </section>
  );
}