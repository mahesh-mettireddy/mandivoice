export interface Card { type: string; data: any }
export interface Reply { id: string; text: string; template_id: string; cards: Card[]; has_speech: boolean }
export interface PlannerStep { step: number; planner: string; goal: string; action: string; ms: number; cache_n?: number | null; prompt_n?: number | null }
export interface TraceRow { tool: string; args: Record<string, unknown>; authz: string; status: string; error_code: string | null; ms: number }
export interface TurnOut {
  conversation_id: string; turn_id: string; replies: Reply[]; goal: string | null; planner: PlannerStep[]; trace: TraceRow[];
  confirm_numbers: string[]; language_status: string; ui_catalog: boolean; llm_available: boolean;
}
export interface ChatMsg {
  id: string; role: "user" | "assistant"; text: string; cards?: Card[]; hasSpeech?: boolean; turn?: { planner: PlannerStep[]; trace: TraceRow[]; voice?: boolean };
  source?: "voice" | "text"; confirm?: string[]; lang?: string;
}
export interface LangInfo { code: string; name_en: string; name_native: string; status: string; ui_catalog: boolean; tts_dir: string | null }
export interface Readiness {
  llm: { state: string; warm?: string }; asr: { state: string; model: string; error: string | null; by_lang?: Record<string, string> }; tts: Record<string, string>;
  db: { state: string }; market: { state: string }; downloads?: Record<string, { state: string; done: number; total: number; error: string | null }>;
}
export interface Me { authenticated: boolean; user?: { id: string; handle: string; display_name: string; preferred_lang: string; state: string | null; district: string | null; contact_phone: string | null }; csrf?: string }
