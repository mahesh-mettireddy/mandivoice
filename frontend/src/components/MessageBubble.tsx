import CardView from "./CardView";
import { useApp } from "../ctx";
import type { ChatMsg } from "../types";

interface Props {
  m: ChatMsg;
  activeId: string | null;
  stepsOpen: boolean;
  onToggleListen: (m: ChatMsg) => void;
  onToggleSteps: (id: string) => void;
  onEdit: (text: string) => void;
  onChanged: () => void;
}

/** One chat message with its cards, controls and optional trace. Rendered inside a LangScope. */
export default function MessageBubble({ m, activeId, stepsOpen, onToggleListen, onToggleSteps, onEdit, onChanged }: Props) {
  const { t } = useApp();
  return (
    <div className={`fade-in min-w-0 max-w-[94%] p-3 ${m.role === "user" ? "bubble-user" : "bubble-bot"}`}>
      {m.role === "user" && m.source === "voice" && <div className="text-xs opacity-80">🎤 {t("heard")}</div>}
      <p className="whitespace-pre-wrap break-words text-base">{m.text}</p>
      {m.role === "user" && (
        <button className="mt-1 min-h-12 rounded-lg px-2 text-sm underline" onClick={() => onEdit(m.text)}>{t("edit_resend")}</button>
      )}
      {m.cards?.map((c, i) => <div key={i} className="mt-2 text-ink"><CardView card={c} onChanged={onChanged} /></div>)}
      {m.role === "assistant" && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {m.hasSpeech && (
            <button className="min-h-12 rounded-xl border border-leaf-600 px-3 text-leaf-700" aria-pressed={activeId === m.id} onClick={() => onToggleListen(m)}>
              {activeId === m.id ? "■ " + t("stop") : "🔊 " + t("speak")}
            </button>
          )}
          {m.turn && (
            <button className="min-h-12 rounded-xl px-3 text-sm text-soil-700 underline" onClick={() => onToggleSteps(m.id)} aria-expanded={stepsOpen}>
              {stepsOpen ? t("hide_steps") : t("show_steps")}
            </button>
          )}
        </div>
      )}
      {stepsOpen && m.turn && (
        <ol className="mt-2 space-y-1 rounded-xl bg-soil-50 p-2 text-xs text-ink">
          {m.turn.planner.map((p) => <li key={"p" + p.step}>{t("step_planner")} {p.step}: {p.planner} → <b>{p.action}</b> ({p.goal}) · {p.ms} {t("ms")}{p.prompt_n != null ? ` · prompt ${p.prompt_n} / cached ${p.cache_n ?? 0}` : ""}</li>)}
          {m.turn.trace.map((r, i) => <li key={"t" + i}>{t("step_tool")}: <b>{r.tool}</b> · {t("authz")}: {r.authz} · {r.status}{r.error_code ? ` (${r.error_code})` : ""} · {r.ms} {t("ms")}<br /><code className="break-all">{JSON.stringify(r.args)}</code></li>)}
        </ol>
      )}
      {m.confirm && m.confirm.length > 0 && <p className="mt-1 text-xs text-alert-700">⚠ {m.confirm.join(", ")}</p>}
    </div>
  );
}
