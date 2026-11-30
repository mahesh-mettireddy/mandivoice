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
  const opening = useRef(false);
  const generation = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const stream = useRef<MediaStream | null>(null);
  // live input level 0..1 for the voice visual (Web Audio analyser on the same stream; nothing is kept)
  const level = useRef(0);
  const meter = useRef<{ ctx: AudioContext; raf: number } | null>(null);
  const stopMeter = useCallback(() => {
    if (meter.current) { cancelAnimationFrame(meter.current.raf); void meter.current.ctx.close().catch(() => undefined); meter.current = null; }
    level.current = 0;
  }, []);
  const startMeter = useCallback((st: MediaStream) => {
    try {
      const ctx = new AudioContext();
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      ctx.createMediaStreamSource(st).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const tick = () => {
        an.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; sum += v * v; }
        level.current = level.current * 0.6 + Math.min(1, Math.sqrt(sum / buf.length) * 4) * 0.4;
        if (meter.current) meter.current.raf = requestAnimationFrame(tick);
      };
      meter.current = { ctx, raf: requestAnimationFrame(tick) };
    } catch { /* the visual keeps its idle animation */ }
  }, []);

  const stop = useCallback(() => {
    window.clearTimeout(timer.current);
    if (rec.current && rec.current.state !== "inactive") rec.current.stop();
  }, []);

  const discard = useCallback(() => {
    generation.current += 1;
    window.clearTimeout(timer.current);
    if (rec.current && rec.current.state !== "inactive") rec.current.stop();
    rec.current = null;
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    stopMeter();
    setRecording(false);
  }, [stopMeter]);

  const start = useCallback(async () => {
    if (opening.current || rec.current) return;
    const s = micSupport();
    if (s !== "ok") { setError(s); return; }
    const current = generation.current;
    opening.current = true;
    try {
      const st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
      if (current !== generation.current) {
        st.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = st;
      const mime = MIMES.find((m) => MediaRecorder.isTypeSupported(m));
      const mr = new MediaRecorder(st, mime ? { mimeType: mime } : undefined);
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
      mr.onstop = () => {
        st.getTracks().forEach((t) => t.stop());
        stopMeter();
        if (current !== generation.current) return;
        window.clearTimeout(timer.current);
        rec.current = null;
        stream.current = null;
        setRecording(false);
        const blob = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
        if (blob.size > 0) onDone(blob);
      };
      rec.current = mr;
      startMeter(st);
      mr.start();
      setRecording(true);
      setError(null);
      timer.current = window.setTimeout(stop, maxSeconds * 1000);
    } catch {
      if (current === generation.current) {
        discard();
        setError("denied");
      }
    } finally {
      opening.current = false;
    }
  }, [discard, maxSeconds, onDone, stop, startMeter, stopMeter]);

  useEffect(() => discard, [discard]);
  return { recording, error, start, stop, discard, level };
}

type SpeechItem = { id: string; text: string; lang?: string };

function fetchSpeech(id: string, signal: AbortSignal, part: number) {
  return api<Blob>(`/api/messages/${id}/speech?part=${part}`, { method: "POST", signal })
    .then((blob) => ({ blob }), (error: unknown) => ({ error }));
}

function playAudio(blob: Blob, signal: AbortSignal, onPlaying: () => void) {
  return new Promise<void>((resolve) => {
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    const finish = () => {
      signal.removeEventListener("abort", finish);
      audio.onended = audio.onerror = audio.onplaying = null;
      audio.pause();
      URL.revokeObjectURL(url);
      resolve();
    };
    signal.addEventListener("abort", finish, { once: true });
    audio.onended = audio.onerror = finish;
    audio.onplaying = onPlaying;
    void audio.play().catch(finish);
  });
}

function playBrowser(text: string, lang: string, signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = SPEECH_LANG[lang] ?? "en-IN";
    const finish = () => {
      signal.removeEventListener("abort", cancel);
      utterance.onend = utterance.onerror = null;
      resolve();
    };
    const cancel = () => {
      finish();
      window.speechSynthesis.cancel();
    };
    signal.addEventListener("abort", cancel, { once: true });
    utterance.onend = utterance.onerror = finish;
    window.speechSynthesis.speak(utterance);
  });
}

/** Prepare at most one reply ahead while the current audio plays. */
export function usePlayer(lang: string) {
  const [speaking, setSpeaking] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const current = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    current.current?.abort();
    current.current = null;
    setSpeaking(false);
    setActiveId(null);
    setNote(null);
  }, []);

  useEffect(() => () => current.current?.abort(), []);

  const play = useCallback(async (items: SpeechItem[]) => {
    stop();
    if (!items.length) return;
    const controller = new AbortController();
    current.current = controller;
    const { signal } = controller;
    setSpeaking(true);
    try {
      // Each reply is spoken part by part: the short first sentence starts playing quickly,
      // and the next part is synthesized while the current one plays.
      for (const item of items) {
        if (signal.aborted) break;
        setActiveId(item.id);
        setNote(null);
        let part = 0;
        let pending = fetchSpeech(item.id, signal, 0);
        while (!signal.aborted) {
          const result = await pending;
          if (signal.aborted) break;
          if ("blob" in result && result.blob && result.blob.size > 0) {
            const nextPart = part + 1;
            let prefetched = false;
            const prefetch = () => {
              if (!prefetched && !signal.aborted) {
                prefetched = true;
                pending = fetchSpeech(item.id, signal, nextPart);
              }
            };
            await playAudio(result.blob, signal, prefetch);
            prefetch();
            part = nextPart;
            continue;
          }
          if ("error" in result && result.error instanceof ApiError) {
            if (result.error.status === 503 && window.speechSynthesis && part === 0) {
              setNote("browser");
              await playBrowser(item.text, item.lang ?? lang, signal);
            } else if (result.error.code === "RATE_LIMITED") {
              setNote("rate");
            }
          }
          break; // no more parts (empty answer) or an error
        }
      }
    } finally {
      if (current.current === controller) {
        current.current = null;
        setSpeaking(false);
        setActiveId(null);
      }
    }
  }, [lang, stop]);

  return { speaking, activeId, note, play, stop };
}
