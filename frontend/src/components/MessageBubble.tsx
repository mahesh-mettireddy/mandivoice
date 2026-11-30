import CardView from "./CardView";
import Icon from "./Icon";
import Pipeline from "./Pipeline";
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

/** One chat message with its cards, controls, the agent pipeline and the optional raw trace. Rendered inside a LangScope. */
export default function MessageBubble({ m, activeId, stepsOpen, onToggleListen, onToggleSteps, onEdit, onChanged }: Props) {
  const { t } = useApp();
  const playing = activeId === m.id;
  if (m.role === "user") {
    return (
      <div className="bubble-user fade-in">
        {m.source === "voice" && <span className="heard-chip"><Icon name="talk" size={13} /> {t("heard")}</span>}
        <p className="whitespace-pre-wrap break-words">{m.text}</p>
        <button className="bubble-link" onClick={() => onEdit(m.text)}>{t("edit_resend")}</button>
      </div>
    );
  }
  return (
    <div className="bubble-bot fade-in">
      {m.turn && <Pipeline voice={m.turn.voice} planner={m.turn.planner} trace={m.turn.trace} />}
      <p className="whitespace-pre-wrap break-words">{m.text}</p>
      {m.cards?.map((c, i) => <div key={i} className="mt-3"><CardView card={c} onChanged={onChanged} /></div>)}
      <div className="bubble-actions">
        {m.hasSpeech && (
          <button className="pill-btn" data-on={playing ? "1" : undefined} aria-pressed={playing} onClick={() => onToggleListen(m)}>
            {playing ? <span className="eq" aria-hidden="true"><i /><i /><i /></span> : <Icon name="speaking" size={16} />}
            {playing ? t("stop") : t("speak")}
          </button>
        )}
        {m.turn && (
          <button className="pill-btn pill-quiet" onClick={() => onToggleSteps(m.id)} aria-expanded={stepsOpen}>
            {stepsOpen ? t("hide_steps") : t("show_steps")}
          </button>
        )}
      </div>
      {stepsOpen && m.turn && (
        <ol className="trace-list">
          {m.turn.planner.map((p) => <li key={"p" + p.step}>{t("step_planner")} {p.step}: {p.planner} → <b>{p.action}</b> ({p.goal}) · {p.ms} {t("ms")}{p.prompt_n != null ? ` · prompt ${p.prompt_n} / cached ${p.cache_n ?? 0}` : ""}</li>)}
          {m.turn.trace.map((r, i) => <li key={"t" + i}>{t("step_tool")}: <b>{r.tool}</b> · {t("authz")}: {r.authz} · {r.status}{r.error_code ? ` (${r.error_code})` : ""} · {r.ms} {t("ms")}<br /><code className="break-all">{JSON.stringify(r.args)}</code></li>)}
        </ol>
      )}
      {m.confirm && m.confirm.length > 0 && <p className="confirm-note">{m.confirm.join(", ")}</p>}
    </div>
  );
}
