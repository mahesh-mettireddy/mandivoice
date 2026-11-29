import type { Card } from "../types";
import MarketCard from "./MarketCard";

// Card registry. Later slices add listing, approval, match, offer, trade and receipt cards here.
export default function CardView({ card, onChanged }: { card: Card; onChanged?: () => void }) {
  void onChanged;
  switch (card.type) {
    case "market": return <MarketCard data={card.data} />;
    default: return null;
  }
}
