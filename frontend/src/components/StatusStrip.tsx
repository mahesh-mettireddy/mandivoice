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
  const dls = Object.values(readiness?.downloads ?? {});
  const dl = dls.some((d) => d.state === "downloading");
  const pct = dls.length ? Math.round((100 * dls.reduce((a, d) => a + (d.state === "ready" ? d.total : d.done), 0)) / dls.reduce((a, d) => a + d.total, 0)) : 0;
  const items: [string, string | undefined][] = [
    ["r_llm", readiness?.llm.state], ["r_asr", readiness?.asr.state], ["r_tts", readiness?.tts?.[lang] ?? readiness?.tts?.en], ["r_data", readiness?.market.state],
  ];
  return (
    <div className="sticky top-0 z-10 border-b border-leaf-100 bg-white/90 px-3 py-2 backdrop-blur">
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
              <li key={k} className="flex items-center gap-1 rounded-full bg-soil-50 px-2 py-0.5">
                <span className={`inline-block h-2.5 w-2.5 rounded-full ${d.cls} ${d.label === "preparing" ? "animate-pulse" : ""}`} aria-hidden="true" />
                <span>{t(k as any)}: {t(d.label)}</span>
              </li>
            );
          })}
        </ul>
      </div>
      {dl && <div className="mx-auto mt-1 max-w-3xl" role="status"><div className="h-2 overflow-hidden rounded-full bg-leaf-100"><div className="h-full bg-leaf-600 transition-all" style={{ width: pct + "%" }} /></div><p className="text-xs text-soil-700">{t("downloading")} {pct}%</p></div>}
      {cur && cur.status !== "verified" && (
        <p className="mx-auto mt-1 max-w-3xl text-xs text-sun-600" role="note">
          {cur.status === "unavailable" ? t("st_unavailable") + " · " : ""}{t("experimental_notice")} {!cur.ui_catalog && t("fallback_labels")}
        </p>
      )}
    </div>
  );
}
