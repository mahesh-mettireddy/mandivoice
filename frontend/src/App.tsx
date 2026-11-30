import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, setCsrf } from "./api";
import StatusStrip, { LanguagePicker } from "./components/StatusStrip";
import { Ctx, type Announcement } from "./ctx";
import { tr, type Key } from "./i18n";
import Account from "./screens/Account";
import Deals from "./screens/Deals";
import History from "./screens/History";
import Market from "./screens/Market";
import Talk from "./screens/Talk";
import type { LangInfo, Me, Readiness } from "./types";

const TABS: { id: string; key: Key; icon: string }[] = [
  { id: "talk", key: "tab_talk", icon: "🎤" },
  { id: "market", key: "tab_market", icon: "📈" },
  { id: "deals", key: "tab_deals", icon: "🤝" },
  { id: "history", key: "tab_history", icon: "🧾" },
  { id: "account", key: "sign_in", icon: "👤" },
];

export default function App() {
  const [lang, setLangState] = useState<string>(() => localStorage.getItem("mv_lang") || "en");
  const [languages, setLanguages] = useState<LangInfo[]>([]);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [me, setMe] = useState<Me>({ authenticated: false });
  const [tab, setTab] = useState("talk");
  const [inbox, setInbox] = useState<any>(null);
  const [announceTick, setTick] = useState(0);
  const annRef = useRef<Announcement[]>([]);
  const sinceRef = useRef<string | null>(null);
  const authed = me.authenticated;
  const refreshInbox = useCallback(() => {
    if (!authed) return;
    const q = sinceRef.current ? `?since=${encodeURIComponent(sinceRef.current)}` : "";
    api<any>("/api/inbox" + q).then((r) => {
      setInbox(r);
      if (r.server_time) sinceRef.current = r.server_time;
      if (r.new_messages?.length) { annRef.current.push(...r.new_messages); setTick((n) => n + 1); }
    }).catch(() => undefined);
  }, [authed]);
  const takeAnnouncements = useCallback(() => { const x = annRef.current; annRef.current = []; return x; }, []);
  useEffect(() => {
    if (!authed) { setInbox(null); sinceRef.current = null; annRef.current = []; return; }
    sinceRef.current = new Date().toISOString();
    refreshInbox();
    const id = window.setInterval(refreshInbox, 5000);
    const onVisible = () => { if (document.visibilityState === "visible") refreshInbox(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { window.clearInterval(id); document.removeEventListener("visibilitychange", onVisible); };
  }, [authed, refreshInbox]);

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

  const ctx = useMemo(() => ({ lang, setLang, languages, readiness, me, refreshMe, t: (k: Key) => tr(lang, k), go: setTab, inbox, refreshInbox, takeAnnouncements, announceTick }), [lang, setLang, languages, readiness, me, refreshMe, inbox, refreshInbox, takeAnnouncements, announceTick]);

  const body = tab === "talk" ? <Talk /> : (
    <div className="min-h-0 flex-1 overflow-y-auto">{tab === "market" ? <Market /> : tab === "deals" ? <Deals /> : tab === "history" ? <History /> : <Account />}</div>
  );

  return (
    <Ctx.Provider value={ctx}>
      <div className="flex h-dvh flex-col overflow-hidden">
        <header className="hero shrink-0 px-3 py-2 text-white">
          <div className="mx-auto flex max-w-3xl items-center justify-between gap-2">
            <h1 className="truncate text-xl font-extrabold tracking-tight">{ctx.t("app")}</h1>
            <LanguagePicker />
          </div>
        </header>
        <StatusStrip />
        <main className="flex min-h-0 flex-1 flex-col">{body}</main>
        <nav className="shrink-0 border-t border-leaf-100 bg-white" aria-label="main">
          <ul className="mx-auto flex max-w-3xl gap-1 p-1">
            {TABS.map((x) => (
              <li key={x.id} className="min-w-0 flex-1">
                <button onClick={() => setTab(x.id)} aria-current={tab === x.id ? "page" : undefined}
                  className={`nav-pill flex min-h-14 w-full flex-col items-center justify-center rounded-2xl border-t-4 px-0.5 text-[11px] leading-tight ${tab === x.id ? "border-leaf-600 bg-leaf-100 font-bold text-leaf-900" : "border-transparent text-soil-700"}`}>
                  <span aria-hidden="true" className="text-lg leading-none">{x.icon}</span>
                  <span className="max-w-full truncate">{x.id === "account" && me.authenticated ? (me.user?.display_name ?? "").slice(0, 10) : ctx.t(x.key)}</span>
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </Ctx.Provider>
  );
}