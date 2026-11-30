import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { SPEECH_LANG } from "./i18n";

const MIMES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

export function micSupport(): "ok" | "insecure" | "unsupported" {
  if (!window.isSecureContext) return "insecure";
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return "unsupported";
  return "ok";
}

/** Push/toggle recorder with MIME negotiation and a hard time cap (R-VOICE-01). */
export function useRecorder(maxSeconds: number, onDone: (blob: Blob) => void) {
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<"denied" | "insecure" | "unsupported" | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<number | undefined>(undefined);
  const stream = useRef<MediaStream | null>(null);

  const stop = useCallback(() => {
    window.clearTimeout(timer.current);
    if (rec.current && rec.current.state !== "inactive") rec.current.stop();
  }, []);

  const start = useCallback(async () => {
    const s = micSupport();
    if (s !== "ok") { setError(s); return; }
    try {
      const st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
      stream.current = st;
      const mime = MIMES.find((m) => MediaRecorder.isTypeSupported(m));
      const mr = new MediaRecorder(st, mime ? { mimeType: mime } : undefined);
      chunks.current = [];
      mr.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
      mr.onstop = () => {
        st.getTracks().forEach((t) => t.stop());
        setRecording(false);
        const blob = new Blob(chunks.current, { type: mr.mimeType || "audio/webm" });
        if (blob.size > 0) onDone(blob);
      };
      rec.current = mr;
      mr.start();
      setRecording(true);
      setError(null);
      timer.current = window.setTimeout(stop, maxSeconds * 1000);
    } catch {
      setError("denied");
    }
  }, [maxSeconds, onDone, stop]);

  useEffect(() => () => { window.clearTimeout(timer.current); stream.current?.getTracks().forEach((t) => t.stop()); }, []);
  return { recording, error, start, stop };
}

/** Plays spoken replies one after another; falls back to browser speech when no neural voice is installed (R-VOICE-05.4). */
export function usePlayer(lang: string) {
  const [speaking, setSpeaking] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const cancelled = useRef(false);
  const runId = useRef(0);

  const stop = useCallback(() => {
    cancelled.current = true;
    audio.current?.pause();
    window.speechSynthesis?.cancel();
    setSpeaking(false);
    setActiveId(null);
  }, []);

  const playOne = useCallback(async (id: string, text: string) => {
    try {
      const blob = await api<Blob>(`/api/messages/${id}/speech`, { method: "POST" });
      const url = URL.createObjectURL(blob);
      await new Promise<void>((resolve) => {
        const a = new Audio(url);
        audio.current = a;
        a.onended = () => { URL.revokeObjectURL(url); resolve(); };
        a.onerror = () => { URL.revokeObjectURL(url); resolve(); };
        a.onpause = () => { URL.revokeObjectURL(url); resolve(); };
        a.play().catch(() => resolve());
      });
      setNote(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 503 && window.speechSynthesis) {
        await new Promise<void>((resolve) => {
          const u = new SpeechSynthesisUtterance(text);
          u.lang = SPEECH_LANG[lang] ?? "en-IN";
          u.onend = () => resolve();
          u.onerror = () => resolve();
          window.speechSynthesis.speak(u);
        });
        setNote("browser");
      } else if (e instanceof ApiError && e.code === "RATE_LIMITED") {
        setNote("rate");
      }
    }
  }, [lang]);

  const play = useCallback(async (items: { id: string; text: string }[]) => {
    audio.current?.pause();
    window.speechSynthesis?.cancel();
    cancelled.current = false;
    const mine = ++runId.current;
    setSpeaking(true);
    for (const it of items) {
      if (cancelled.current || mine !== runId.current) break;
      setActiveId(it.id);
      await playOne(it.id, it.text);
    }
    if (mine === runId.current && !cancelled.current) { setSpeaking(false); setActiveId(null); }
  }, [playOne]);

  return { speaking, activeId, note, play, stop };
}
