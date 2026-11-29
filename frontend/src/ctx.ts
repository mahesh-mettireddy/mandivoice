import { createContext, useContext } from "react";
import type { Card, LangInfo, Me, Readiness } from "./types";
import { tr, type Key } from "./i18n";

export interface Announcement { id: string; text: string; cards: Card[]; has_speech: boolean }
export interface AppCtx {
  lang: string; setLang: (l: string) => void; languages: LangInfo[]; readiness: Readiness | null;
  me: Me; refreshMe: () => Promise<void>; t: (k: Key) => string; go: (tab: string) => void;
  inbox: any; refreshInbox: () => void; takeAnnouncements: () => Announcement[]; announceTick: number;
}
export const Ctx = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(Ctx);
export { tr };

export function rupees(paise: number | null | undefined): string {
  if (paise == null) return "–";
  const r = Math.floor(paise / 100), p = paise % 100;
  return "₹" + r.toLocaleString("en-IN") + (p ? "." + String(p).padStart(2, "0") : "");
}
export function kg(grams: number): string {
  const v = grams / 1000;
  return (Number.isInteger(v) ? v.toLocaleString("en-IN") : String(v)) + " kg";
}
