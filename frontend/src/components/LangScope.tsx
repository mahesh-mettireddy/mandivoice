import { useMemo, type ReactNode } from "react";
import { Ctx, tr, useApp } from "../ctx";
import type { Key } from "../i18n";

/** Renders a subtree in a fixed language, so an old message and its card keep the language they were written in (MV-11). */
export default function LangScope({ lang, children }: { lang: string; children: ReactNode }) {
  const outer = useApp();
  const value = useMemo(() => ({ ...outer, lang, t: (k: Key) => tr(lang, k) }), [outer, lang]);
  return <Ctx.Provider value={value}><div lang={lang} className="min-w-0">{children}</div></Ctx.Provider>;
}
