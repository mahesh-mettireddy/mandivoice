import { createContext, useContext, useState } from "react";
import { useApp } from "../ctx";

/** True inside the Deals screen, where every pending approval is shown once, in one list at the top (MV-09). */
export const DealsHostCtx = createContext(false);

/**
 * Where an approval card created by a button should appear.
 * In Deals it is not rendered inline: the inbox refreshes and the single pending list shows it.
 * Elsewhere (the chat) it is rendered inline under the control that created it.
 */
export function useApprovalSlot(): { card: any; show: (c: any) => void; queued: boolean } {
  const host = useContext(DealsHostCtx);
  const { refreshInbox } = useApp();
  const [card, setCard] = useState<any>(null);
  const [queued, setQueued] = useState(false);
  const show = (c: any) => {
    if (host) { setQueued(true); refreshInbox(); window.setTimeout(refreshInbox, 800); } else setCard(c);
  };
  return { card, show, queued };
}
