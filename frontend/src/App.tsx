import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, setCsrf } from "./api";
import Icon from "./components/Icon";
import StatusStrip, { LanguagePicker } from "./components/StatusStrip";
import { Ctx, type Announcement } from "./ctx";
import { tr, type Key } from "./i18n";
import Account from "./screens/Account";
import Deals from "./screens/Deals";
import History from "./screens/History";
import Market from "./screens/Market";
import Talk from "./screens/Talk";
import type { LangInfo, Me, Readiness } from "./types";

const TABS: { id: string; key: Key }[] = [
  { id: "talk", key: "tab_talk" },
  { id: "market", key: "tab_market" },
  { id: "deals", key: "tab_deals" },
  { id: "history", key: "tab_history" },
  { id: "account", key: "sign_in" },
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
      } catch { if (!stop) timer = window.setTimeout(poll, 5000); }
    };
    void poll();
    return () => { stop = true; window.clearTimeout(timer); };
  }, []);

  const ctx = useMemo(() => ({ lang, setLang, languages, readiness, me, refreshMe, t: (k: Key) => tr(lang, k), go: setTab, inbox, refreshInbox, takeAnnouncements, announceTick }), [lang, setLang, languages, readiness, me, refreshMe, inbox, refreshInbox, takeAnnouncements, announceTick]);

  const body = tab === "talk" ? null : (
    <div className="min-h-0 flex-1 overflow-y-auto">{tab === "market" ? <Market /> : tab === "deals" ? <Deals /> : tab === "history" ? <History /> : <Account />}</div>
  );

  return (
    <Ctx.Provider value={ctx}>
      <div className="app-shell">
        <header className="app-header">
          <div className="header-inner">
            <h1 className="brand"><span className="brand-mark"><Icon name="brand" /></span><span>{ctx.t("app")}</span><span className="brand-tag">Voice-to-Deal</span></h1>
            <LanguagePicker />
          </div>
        </header>
        <main className="workspace">
          <StatusStrip />
          <div className="talk-host" hidden={tab !== "talk"}>
            <Talk key={me.user?.id ?? "visitor"} active={tab === "talk"} />
          </div>
          {body}
        </main>
        <nav className="app-nav" aria-label="main">
          <ul>
            {TABS.map((x) => (
              <li key={x.id} className="min-w-0">
                <button onClick={() => setTab(x.id)} aria-current={tab === x.id ? "page" : undefined}
                  className="nav-pill">
                  <Icon name={x.id} size={20} />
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