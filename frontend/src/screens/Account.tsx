import { useEffect, useState } from "react";
import { api, ApiError, setCsrf } from "../api";
import { useApp } from "../ctx";

interface Place { name: string; local: string; districts: { name: string; local: string }[] }

export default function Account() {
  const { t, lang, me, refreshMe, go } = useApp();
  const [mode, setMode] = useState<"in" | "up">("in");
  const [handle, setHandle] = useState(localStorage.getItem("mv_last_handle") ?? "");
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [places, setPlaces] = useState<Place[]>([]);
  const [state, setState] = useState("Telangana");
  const [district, setDistrict] = useState("Hyderabad");
  const [phone, setPhone] = useState(me.user?.contact_phone ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [credits, setCredits] = useState<any>(null);
  useEffect(() => { api<Place[]>(`/api/places?lang=${lang}`).then(setPlaces).catch(() => undefined); }, [lang]);
  useEffect(() => { setPhone(me.user?.contact_phone ?? ""); }, [me.user?.contact_phone]);
  const districts = places.find((p) => p.name === state)?.districts ?? [];

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try {
      const r = await api<any>(mode === "in" ? "/api/auth/login" : "/api/auth/register", { method: "POST", json: mode === "in" ? { handle, password: pw } : { handle, display_name: name || handle, password: pw, language: lang, state, district } });
      setCsrf(r.csrf); localStorage.setItem("mv_last_handle", r.user.handle);
      await refreshMe(); setPw("");
      if (mode === "up") setOk(`${t("handle")}: ${r.user.handle}`); else go("talk");
    } catch (e2) { setErr(e2 instanceof ApiError ? (e2.code === "AUTH_REQUIRED" ? t("invalid_login") : e2.message) : t("error")); }
  };
  const savePhone = async () => {
    setErr(null); setOk(null);
    try { await api("/api/me", { method: "PATCH", json: phone ? { contact_phone: phone } : { clear_phone: true } }); await refreshMe(); setOk(t("save") + " ✔"); }
    catch (e) { setErr(e instanceof ApiError ? e.message : t("error")); }
  };
  const signOut = async () => { try { await api("/api/auth/logout", { method: "POST" }); } catch { /* already out */ } setCsrf(""); await refreshMe(); };

  if (me.authenticated && me.user) {
    return (
      <section className="mx-auto max-w-3xl space-y-3 px-3 py-4">
        <div className="rounded-2xl bg-white p-4 shadow-sm">
          <p className="text-sm text-soil-700">{t("signed_in_as")}</p>
          <p className="text-2xl font-bold">{me.user.display_name}</p>
          <p className="text-lg">@{me.user.handle} · {me.user.district}, {me.user.state}</p>
          {ok && <p className="mt-2 font-semibold text-leaf-700" role="status">{ok}</p>}
        </div>
        <div className="space-y-2 rounded-2xl bg-white p-4 shadow-sm">
          <label className="block text-sm font-semibold">{t("phone")}
            <input inputMode="tel" className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 px-3" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765 43210" /></label>
          <p className="text-xs text-soil-700">{t("note_unverified")}</p>
          <button className="min-h-12 w-full rounded-xl bg-leaf-700 font-semibold text-white" onClick={savePhone}>{t("save")}</button>
        </div>
        <button className="min-h-12 w-full rounded-xl border border-alert-700 text-alert-700" onClick={signOut}>{t("sign_out")}</button>
        {err && <p className="text-alert-700" role="alert">{err}</p>}
        <details className="rounded-2xl bg-white p-3" onToggle={async (e) => { if ((e.target as HTMLDetailsElement).open && !credits) setCredits(await api<any>("/api/credits")); }}>
          <summary className="min-h-12 cursor-pointer py-2 font-semibold">{t("credits")}</summary>
          {credits && <ul className="space-y-1 text-sm">{credits.items.map((c: any) => <li key={c.name}><b>{c.name}</b>: {c.licence}{c.note ? ` — ${c.note}` : ""}</li>)}<li>Project: {credits.project_licence}</li></ul>}
        </details>
      </section>
    );
  }
  return (
    <section className="mx-auto max-w-3xl px-3 py-4">
      <form onSubmit={submit} className="space-y-3 rounded-2xl bg-white p-4 shadow-sm">
        <div className="grid grid-cols-2 gap-2" role="tablist">
          <button type="button" role="tab" aria-selected={mode === "in"} className={`min-h-12 rounded-xl font-semibold ${mode === "in" ? "bg-leaf-700 text-white" : "border border-leaf-600"}`} onClick={() => setMode("in")}>{t("sign_in")}</button>
          <button type="button" role="tab" aria-selected={mode === "up"} className={`min-h-12 rounded-xl font-semibold ${mode === "up" ? "bg-leaf-700 text-white" : "border border-leaf-600"}`} onClick={() => setMode("up")}>{t("register")}</button>
        </div>
        <label className="block text-sm font-semibold">{t("handle")}
          <input autoComplete="username" autoCapitalize="none" className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 px-3" value={handle} onChange={(e) => setHandle(e.target.value)} required minLength={3} /></label>
        {mode === "up" && <label className="block text-sm font-semibold">{t("display_name")}
          <input className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 px-3" value={name} onChange={(e) => setName(e.target.value)} lang={lang} required maxLength={40} /></label>}
        <label className="block text-sm font-semibold">{t("password")}
          <div className="flex gap-2"><input type={showPw ? "text" : "password"} autoComplete={mode === "in" ? "current-password" : "new-password"} className="mt-1 min-h-12 min-w-0 w-full rounded-xl border border-leaf-600 px-3" value={pw} onChange={(e) => setPw(e.target.value)} required minLength={8} />
            <button type="button" className="mt-1 min-h-12 rounded-xl border border-leaf-600 px-3" onClick={() => setShowPw(!showPw)}>{showPw ? t("hide") : t("show")}</button></div></label>
        {mode === "up" && <>
          <label className="block text-sm font-semibold">{t("state")}
            <select className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 bg-white px-2" value={state} onChange={(e) => { setState(e.target.value); setDistrict(places.find((p) => p.name === e.target.value)?.districts[0]?.name ?? ""); }}>
              {places.map((p) => <option key={p.name} value={p.name}>{p.local} ({p.name})</option>)}</select></label>
          <label className="block text-sm font-semibold">{t("district")}
            <select className="mt-1 min-h-12 w-full rounded-xl border border-leaf-600 bg-white px-2" value={district} onChange={(e) => setDistrict(e.target.value)}>
              {districts.map((d) => <option key={d.name} value={d.name}>{d.local} ({d.name})</option>)}</select></label>
        </>}
        {err && <p className="text-alert-700" role="alert">{err}</p>}
        <button type="submit" className="min-h-14 w-full rounded-xl bg-leaf-700 text-lg font-bold text-white">{mode === "in" ? t("sign_in") : t("register")}</button>
      </form>
    </section>
  );
}
