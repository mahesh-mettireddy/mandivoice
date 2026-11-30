import type { TurnActivity } from "../api";
import { useApp } from "../ctx";
import { ui } from "../i18n_ui";
import type { PlannerStep, TraceRow } from "../types";

export const TOOL_LABELS: Record<string, string> = {
  get_market_prices: "Market prices", search_markets: "Find markets", search_sellers: "Find sellers",
  create_listing: "Listing draft", publish_listing: "Publish listing", create_purchase_requirement: "Buying need",
  publish_requirement: "Publish buying need", draft_offer: "Offer draft", submit_offer: "Send offer",
  submit_counteroffer: "Counteroffer", prepare_trade: "Prepare trade", cancel_pending_trade: "Cancel trade", get_trade_history: "Deal history",
};

type State = "done" | "active" | "todo" | "skip";
interface Step { key: "pipe_heard" | "pipe_understood" | "pipe_checked" | "pipe_ran" | "pipe_answered"; state: State; detail?: string }

const secs = (ms?: number | null) => (ms == null ? "" : ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`);

/**
 * The agent's real pipeline for one turn: heard → understood → checked → ran → answered.
 * Live while the turn runs (from streamed activity), then filled with the recorded planner and tool timings.
 * Shows no prompts, ids or arguments.
 */
export default function Pipeline({ voice, live, activity, planner, trace }: {
  voice?: boolean; live?: boolean; activity?: TurnActivity[]; planner?: PlannerStep[]; trace?: TraceRow[];
}) {
  const { lang } = useApp();
  const u = (k: Parameters<typeof ui>[1]) => ui(lang, k);
  let steps: Step[];
  if (live) {
    const ev = activity ?? [];
    const planning = ev.some((e) => e.type === "planning");
    const started = ev.find((e) => e.type === "tool_start");
    const ended = ev.some((e) => e.type === "tool_end");
    steps = [
      { key: "pipe_heard", state: voice ? "done" : "skip" },
      { key: "pipe_understood", state: started ? "done" : "active", detail: started ? (started.path === "direct" ? u("pipe_direct") : started.path === "fallback" ? u("pipe_rules") : u("pipe_llm")) : planning ? u("pipe_llm") : u("pipe_waiting") },
      { key: "pipe_checked", state: started ? "done" : "todo" },
      { key: "pipe_ran", state: ended ? "done" : started ? "active" : "todo", detail: started?.tool ? TOOL_LABELS[started.tool] ?? started.tool : undefined },
      { key: "pipe_answered", state: "todo" },
    ];
  } else {
    const plan = (planner ?? [])[0];
    const tool = (trace ?? [])[0];
    const source = plan?.planner === "llm" ? u("pipe_llm") : plan?.planner === "guard" ? u("pipe_guard") : plan ? (tool ? u("pipe_direct") : u("pipe_rules")) : undefined;
    steps = [
      { key: "pipe_heard", state: voice ? "done" : "skip" },
      { key: "pipe_understood", state: plan ? "done" : "skip", detail: [source, plan?.planner === "llm" ? secs(plan.ms) : ""].filter(Boolean).join(" · ") },
      { key: "pipe_checked", state: tool ? "done" : "skip", detail: tool ? (tool.authz === "approval_required" ? u("pipe_needs_tap") : u("pipe_allowed")) : undefined },
      { key: "pipe_ran", state: tool ? "done" : "skip", detail: tool ? [TOOL_LABELS[tool.tool] ?? tool.tool, secs(tool.ms)].filter(Boolean).join(" · ") : undefined },
      { key: "pipe_answered", state: "done" },
    ];
  }
  const shown = steps.filter((s) => s.state !== "skip");
  return (
    <div className="pipeline" data-live={live ? "1" : undefined} aria-label="agent steps">
      {shown.map((s, i) => (
        <div key={s.key} className="pipe-step" data-state={s.state} style={{ animationDelay: `${i * 70}ms` }}>
          <span className="pipe-dot" aria-hidden="true" />
          <span className="pipe-text"><b>{u(s.key)}</b>{s.detail && <small>{s.detail}</small>}</span>
        </div>
      ))}
    </div>
  );
}
