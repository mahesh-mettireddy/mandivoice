import { useEffect, useRef, type MutableRefObject } from "react";

export type VoicePhase = "idle" | "listening" | "processing" | "speaking";

/**
 * Decorative voice visual (aria-hidden). Idle: a slow breathing orb. Listening: rings follow the real microphone level.
 * Processing: three dots orbit the core. Speaking: equalizer bars. Draws on a canvas; stops when reduced motion is on.
 */
export default function VoiceStage({ phase, level, size = 240 }: { phase: VoicePhase; level: MutableRefObject<number>; size?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const phaseRef = useRef(phase);
  phaseRef.current = phase;

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    c.width = size * dpr;
    c.height = size * dpr;
    const g = c.getContext("2d");
    if (!g) return;
    g.scale(dpr, dpr);
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let smooth = 0;
    const t0 = performance.now();
    const cx = size / 2, cy = size / 2, r0 = size * 0.2;

    const draw = (now: number) => {
      const t = (now - t0) / 1000;
      const p = phaseRef.current;
      const lv = p === "listening" ? level.current : 0;
      smooth += (lv - smooth) * 0.25;
      g.clearRect(0, 0, size, size);

      // halo
      const halo = g.createRadialGradient(cx, cy, r0 * 0.4, cx, cy, size * 0.5);
      const warm = p === "listening" ? "rgba(210,67,42," : "rgba(242,169,0,";
      halo.addColorStop(0, warm + (0.32 + smooth * 0.3) + ")");
      halo.addColorStop(1, warm + "0)");
      g.fillStyle = halo;
      g.beginPath(); g.arc(cx, cy, size * 0.5, 0, Math.PI * 2); g.fill();

      // rings
      const rings = p === "listening" ? 4 : 3;
      for (let i = 0; i < rings; i++) {
        const k = (t * (p === "listening" ? 0.9 : 0.35) + i / rings) % 1;
        const rr = r0 + k * size * 0.3 + smooth * 18;
        g.strokeStyle = (p === "listening" ? "rgba(255,138,101," : "rgba(246,213,128,") + (1 - k) * 0.55 + ")";
        g.lineWidth = 1.5 + (1 - k) * 1.5;
        g.beginPath(); g.arc(cx, cy, rr, 0, Math.PI * 2); g.stroke();
      }

      // core
      const breathe = p === "idle" ? Math.sin(t * 1.6) * 3 : 0;
      const rc = r0 + breathe + smooth * 22;
      const core = g.createLinearGradient(cx - rc, cy - rc, cx + rc, cy + rc);
      if (p === "listening") { core.addColorStop(0, "#FF8A65"); core.addColorStop(1, "#D2432A"); }
      else if (p === "speaking") { core.addColorStop(0, "#5FD38D"); core.addColorStop(1, "#1E7A4C"); }
      else { core.addColorStop(0, "#FFD25C"); core.addColorStop(0.55, "#F2A900"); core.addColorStop(1, "#E0701B"); }
      g.fillStyle = core;
      g.shadowColor = p === "listening" ? "rgba(210,67,42,.6)" : "rgba(242,169,0,.55)";
      g.shadowBlur = 28;
      g.beginPath(); g.arc(cx, cy, rc, 0, Math.PI * 2); g.fill();
      g.shadowBlur = 0;

      // inner glyph
      g.fillStyle = "rgba(15,31,24,.9)";
      if (p === "speaking") {
        for (let i = 0; i < 5; i++) {
          const h = 8 + Math.abs(Math.sin(t * 7 + i * 1.3)) * rc * 0.9;
          g.fillRect(cx - 22 + i * 10, cy - h / 2, 5, h);
        }
      } else if (p === "processing") {
        for (let i = 0; i < 3; i++) {
          const a = t * 3 + (i * Math.PI * 2) / 3;
          g.beginPath(); g.arc(cx + Math.cos(a) * rc * 0.45, cy + Math.sin(a) * rc * 0.45, 4.5, 0, Math.PI * 2); g.fill();
        }
      } else {
        // microphone glyph
        g.beginPath(); g.roundRect(cx - 7, cy - 17, 14, 24, 7); g.fill();
        g.strokeStyle = "rgba(15,31,24,.9)"; g.lineWidth = 2.6; g.lineCap = "round";
        g.beginPath(); g.arc(cx, cy - 2, 13, 0.15 * Math.PI, 0.85 * Math.PI); g.stroke();
        g.beginPath(); g.moveTo(cx, cy + 11); g.lineTo(cx, cy + 18); g.stroke();
      }
      if (!reduce) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [level, size]);

  return <canvas ref={ref} className="voice-stage" style={{ width: size, height: size }} aria-hidden="true" />;
}
