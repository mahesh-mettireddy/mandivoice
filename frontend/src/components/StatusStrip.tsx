import { useApp } from "../ctx";

function dot(state: string | undefined): { cls: string; label: "ready" | "preparing" | "missing" | "failed" } {
  if (state === "ready") return { cls: "bg-leaf-600", label: "ready" };
  if (state === "failed") return { cls: "bg-alert-700", label: "failed" };
  if (state === "missing") return { cls: "bg-slate-400", label: "missing" };
  return { cls: "bg-sun-500", label: "preparing" };
}

/** Compact language picker with the honest status next to it (R-LANG-02). Sits in the header. */
export function LanguagePicker() {
  const { lang, setLang, languages, t } = useApp();
  const current = languages.find((item) => item.code === lang);
  const status = (value: string) => t(value === "verified" ? "st_verified" : value === "experimental" ? "st_experimental" : "st_unavailable");
  return (
    <div className="min-w-0">
      <label className="language-picker">
        <span className="language-face" aria-hidden="true">
          <strong>{current?.name_native ?? t("language")}</strong>
          {current && <small>{status(current.status)}</small>}
        </span>
        <select className="language-select" value={lang} onChange={(e) => setLang(e.target.value)} aria-label={t("language")}>
          {!languages.length && <option value={lang}>{t("language")}</option>}
          {languages.map((l) => (
            <option key={l.code} value={l.code}>{l.name_native}{l.name_native !== l.name_en && ` (${l.name_en})`} · {status(l.status)}</option>
          ))}
        </select>
      </label>
    </div>
  );
}

/** Shows service state only when something blocks or slows the next action, with what it means (MV-12). */
export default function StatusStrip() {
  const { lang, readiness, t } = useApp();
  const items: [string, string | undefined][] = [
    ["r_llm", readiness?.llm.state], ["r_asr", readiness?.asr.by_lang?.[lang] ?? readiness?.asr.state], ["r_tts", readiness?.tts?.[lang] ?? readiness?.tts?.en], ["r_data", readiness?.market.state],
  ];
  const pending = readiness ? items.filter(([, s]) => s !== "ready") : [];
  const dls = Object.values(readiness?.downloads ?? {});
  const dl = dls.some((d) => d.state === "downloading");
  const total = dls.reduce((a, d) => a + d.total, 0);
  const pct = total ? Math.round((100 * dls.reduce((a, d) => a + (d.state === "ready" ? d.total : d.done), 0)) / total) : 0;
  if (!readiness || (!pending.length && !dl)) return null;
  return (
    <div className="shrink-0 border-b border-leaf-100 bg-white px-3 py-1" role="status" data-testid="readiness">
      <div className="mx-auto max-w-3xl">
        {dl && <div className="h-1.5 overflow-hidden rounded-full bg-leaf-100"><div className="h-full bg-leaf-600 transition-all" style={{ width: pct + "%" }} /></div>}
        <ul className="flex flex-wrap gap-x-3 gap-y-0.5 py-1 text-xs" aria-label="status">
          {dl && <li>{t("downloading")} {pct}%</li>}
          {pending.map(([k, s]) => {
            const d = dot(s);
            return (
              <li key={k} className="flex items-center gap-1">
                <span className={`inline-block h-2.5 w-2.5 rounded-full ${d.cls} ${d.label === "preparing" ? "animate-pulse" : ""}`} aria-hidden="true" />
                <span>{t(k as any)}: {t(d.label)}</span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}