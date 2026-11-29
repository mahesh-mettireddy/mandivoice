import { useCallback, useEffect, useMemo, useState } from "react";
import { api, setCsrf } from "./api";
import StatusStrip from "./components/StatusStrip";
import { Ctx } from "./ctx";
import { tr, type Key } from "./i18n";
import Market from "./screens/Market";
import Talk from "./screens/Talk";
import type { LangInfo, Me, Readiness } from "./types";

const TABS: { id: string; key: Key; icon: string }[] = [
  { id: "talk", key: "tab_talk", icon: "🎤" },
  { id: "market", key: "tab_market", icon: "📈" },
];

export default function App() {
  const [lang, setLangState] = useState<string>(() => localStorage.getItem("mv_lang") || "en");
  const [languages, setLanguages] = useState<LangInfo[]>([]);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [me, setMe] = useState<Me>({ authenticated: false });
  const [tab, setTab] = useState("talk");

  const setLang = useCallback((l: string) => { setLangState(l); localStorage.setItem("mv_lang", l); document.documentElement.lang = l; }, []);
  const refreshMe = useCallback(async () => {
    try { const m = await api<Me>("/api/auth/me"); setMe(m); if (m.csrf) setCsrf(m.csrf); } catch { setMe({ authenticated: false }); }
  }, []);

  useEffect(() => { document.documentElement.lang = lang; api<LangInfo[]>("/api/languages").then(setLanguages).catch(() => undefined); void refreshMe(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let stop = false, timer: number;
    const poll = async () => {
      try {
        const r = await api<Readiness>("/api/readiness");
        if (stop) return;
        setReadiness(r);
        const allReady = r.llm.state === "ready" && r.asr.state === "ready";
        timer = window.setTimeout(poll, allReady ? 20000 : 3000);
      } catch { timer = window.setTimeout(poll, 5000); }
    };
    void poll();
    return () => { stop = true; window.clearTimeout(timer); };
  }, []);

  const ctx = useMemo(() => ({ lang, setLang, languages, readiness, me, refreshMe, t: (k: Key) => tr(lang, k), go: setTab }), [lang, setLang, languages, readiness, me, refreshMe]);

  return (
    <Ctx.Provider value={ctx}>
      <div className="flex min-h-screen flex-col pb-16">
        <header className="bg-leaf-900 px-4 py-3 text-white">
          <div className="mx-auto flex max-w-3xl items-center justify-between">
            <h1 className="text-xl font-bold">🌾 {ctx.t("app")}</h1>
            <span className="text-sm opacity-90">{me.authenticated ? `${ctx.t("signed_in_as")} ${me.user?.display_name}` : ""}</span>
          </div>
        </header>
        <StatusStrip />
        <main className="flex-1">{tab === "talk" ? <Talk /> : <Market />}</main>
        <nav className="fixed inset-x-0 bottom-0 z-20 border-t border-leaf-100 bg-white" aria-label="main">
          <ul className="mx-auto flex max-w-3xl">
            {TABS.map((x) => (
              <li key={x.id} className="flex-1">
                <button onClick={() => setTab(x.id)} aria-current={tab === x.id ? "page" : undefined}
                  className={`flex min-h-14 w-full flex-col items-center justify-center text-sm ${tab === x.id ? "font-bold text-leaf-700 border-t-4 border-leaf-600" : "text-soil-700 border-t-4 border-transparent"}`}>
                  <span aria-hidden="true">{x.icon}</span>{ctx.t(x.key)}
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </Ctx.Provider>
  );
}
