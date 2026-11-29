import type { Card } from "../types";
import ApprovalCard from "./ApprovalCard";
import { RequirementCard, EmptyMarketCard, HistoryCard, ListingCard, MatchCard } from "./DealCards";
import MarketCard from "./MarketCard";
import ReceiptLink from "./ReceiptLink";

export default function CardView({ card, onChanged }: { card: Card; onChanged?: () => void }) {
  switch (card.type) {
    case "market": return <MarketCard data={card.data} />;
    case "approval": return <ApprovalCard card={card} onDone={onChanged} />;
    case "listing": return <ListingCard data={card.data} onChanged={onChanged} />;
    case "requirement": return <RequirementCard data={card.data} onChanged={onChanged} />;
    case "match": return <MatchCard data={card.data} />;
    case "empty_market": return <EmptyMarketCard data={card.data} />;
    case "history": return <HistoryCard data={card.data} />;
    case "receipt_link": return <ReceiptLink data={card.data} />;
    default: return null;
  }
}