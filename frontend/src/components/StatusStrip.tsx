import { useApp } from "../ctx";

function dot(state: string | undefined): { cls: string; label: "ready" | "preparing" | "missing" | "failed" } {
  if (state === "ready") return { cls: "bg-leaf-600", label: "ready" };
  if (state === "failed") return { cls: "bg-alert-700", label: "failed" };
  if (state === "missing") return { cls: "bg-slate-400", label: "missing" };
  return { cls: "bg-sun-500", label: "preparing" };
}

export default function StatusStrip() {
  const { lang, setLang, languages, readiness, t } = useApp();
  const cur = languages.find((l) => l.code === lang);
  const items: [string, string | undefined][] = [
    ["r_llm", readiness?.llm.state], ["r_asr", readiness?.asr.state], ["r_tts", readiness?.tts?.[lang] ?? readiness?.tts?.en], ["r_data", readiness?.market.state],
  ];
  return (
    <div className="border-b border-leaf-100 bg-white px-3 py-2">
      <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex items-center gap-2 text-sm">
          <span className="font-semibold">{t("language")}</span>
          <select className="min-h-12 rounded-xl border border-leaf-600 bg-white px-2" value={lang} onChange={(e) => setLang(e.target.value)} aria-label={t("language")}>
            {languages.map((l) => (
              <option key={l.code} value={l.code}>{l.name_native} ({l.name_en}) · {l.status === "verified" ? t("st_verified") : l.status === "experimental" ? t("st_experimental") : t("st_unavailable")}</option>
            ))}
          </select>
        </label>
        <ul className="flex flex-wrap gap-3 text-xs" aria-label="status">
          {items.map(([k, s]) => {
            const d = dot(s);
            return (
              <li key={k} className="flex items-center gap-1">
                <span className={`inline-block h-3 w-3 rounded-full ${d.cls}`} aria-hidden="true" />
                <span>{t(k as any)}: {t(d.label)}</span>
              </li>
            );
          })}
        </ul>
      </div>
      {cur && cur.status !== "verified" && (
        <p className="mx-auto mt-1 max-w-3xl text-xs text-sun-600" role="note">
          {cur.status === "unavailable" ? t("st_unavailable") + " · " : ""}{t("experimental_notice")} {!cur.ui_catalog && t("fallback_labels")}
        </p>
      )}
    </div>
  );
}
