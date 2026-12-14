import { useCallback, useEffect, useRef, useState } from "react";

const MIMES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

export function micSupport(): "ok" | "insecure" | "unsupported" {
  if (!window.isSecureContext) return "insecure";
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return "unsupported";
  return "ok";
}

/** Push/toggle recorder with MIME negotiation and a hard time cap (R-VOICE-01). */
export function useRecorder(maxSeconds: number, onDone: (blob: Blob) => void) {
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<"denied" | "insecure" | "unsupported" | "oversize" | "empty" | null>(null);
  const [pending, setPending] = useState(false);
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
      void ctx.resume().catch(() => undefined);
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
    opening.current = false;
    setPending(false);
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
    setPending(true);
    setError(null);
    try {
      const st = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
      if (current !== generation.current) {
        st.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = st;
      const mime = MIMES.find((m) => MediaRecorder.isTypeSupported(m));
      if (!mime) {
        discard();
        setError("unsupported");
        return;
      }
      const mr = new MediaRecorder(st, { mimeType: mime });
      const chunks: Blob[] = [];
      const limit = (maxSeconds <= 10 ? 1 : 5) * 1024 * 1024;
      let size = 0;
      function fail(reason: "unsupported" | "oversize") {
        if (generation.current !== current) return;
        chunks.length = 0;
        discard();
        setError(reason);
      }
      mr.onerror = () => fail("unsupported");
      for (const track of st.getAudioTracks()) {
        track.onended = () => { if (rec.current === mr) fail("unsupported"); };
      }
      mr.ondataavailable = (e) => {
        if (generation.current !== current || !e.data.size) return;
        size += e.data.size;
        if (size > limit) { fail("oversize"); return; }
        chunks.push(e.data);
      };
      mr.onstop = () => {
        st.getTracks().forEach((t) => t.stop());
        if (current !== generation.current) return;
        stopMeter();
        window.clearTimeout(timer.current);
        rec.current = null;
        stream.current = null;
        setRecording(false);
        const blob = new Blob(chunks, { type: mr.mimeType || mime });
        if (blob.size > 0) onDone(blob);
        else setError("empty");
      };
      rec.current = mr;
      startMeter(st);
      mr.start(250);
      setRecording(true);
      setError(null);
      timer.current = window.setTimeout(stop, maxSeconds * 1000);
    } catch {
      if (current === generation.current) {
        discard();
        setError("denied");
      }
    } finally {
      if (current === generation.current) {
        opening.current = false;
        setPending(false);
      }
    }
  }, [discard, maxSeconds, onDone, stop, startMeter, stopMeter]);

  useEffect(() => discard, [discard]);
  return { recording, pending, error, start, stop, discard, level };
}
