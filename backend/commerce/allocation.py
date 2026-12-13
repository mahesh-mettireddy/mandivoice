"""Exact goods-only optimizer for independent, divisible, whole-kg lots (C08)."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from shared.core import require

MAX_LOTS = 500


@dataclass(frozen=True)
class ListingLot:
    listing_id: UUID
    stock_kg: int
    rate_paise_per_kg: int
    version: int


@dataclass(frozen=True)
class QuoteLot:
    quote_id: UUID
    stock_kg: int
    rate_paise_per_kg: int
    version: int


Lot = ListingLot | QuoteLot


def lot_id(lot: Lot) -> UUID:
    return lot.listing_id if isinstance(lot, ListingLot) else lot.quote_id


def _select(
    target: int, cap: int | None, split: bool, lots: list[Lot]
) -> tuple[int, int, list[tuple[Lot, int]]]:
    def take(lot: Lot, remaining: int, spent: int) -> int:
        qty = min(remaining, lot.stock_kg)
        return qty if cap is None else min(qty, (cap - spent) // lot.rate_paise_per_kg)

    if not split:
        # The cheapest lot may cover far less of the objective than a dearer lot.
        candidates = [(take(lot, target, 0), lot) for lot in lots]
        if not candidates:
            return 0, 0, []
        k, best = min(
            candidates, key=lambda pair: (-pair[0], pair[0] * pair[1].rate_paise_per_kg, lot_id(pair[1]))
        )
        return k, k * best.rate_paise_per_kg, [(best, k)] if k else []

    # All strictly cheaper units must be taken first for minimal goods cost.
    # Largest stock first minimizes lot count within the marginal price tier.
    total = spent = 0
    legs: list[tuple[Lot, int]] = []
    for lot in sorted(lots, key=lambda l: (l.rate_paise_per_kg, -l.stock_kg, lot_id(l))):
        count = take(lot, target - total, spent)
        if not count:
            break
        total += count
        spent += count * lot.rate_paise_per_kg
        legs.append((lot, count))
    return total, spent, legs


def allocate(target: int, cap: int | None, split: bool, lots: list[Lot]) -> dict[str, Any]:
    """None means explicitly unlimited. Missing or unknown limits must never enter this function."""
    require(type(target) is int and 0 <= target <= 1_000_000, "INVALID_TARGET")
    require(cap is None or (type(cap) is int and 0 <= cap <= 10**12), "INVALID_BUDGET")
    require(type(split) is bool, "UNKNOWN_SPLIT")
    require(len(lots) <= MAX_LOTS, "NARROW_SEARCH")
    require(len({type(l) for l in lots}) <= 1, "MIXED_INVENTORY")
    for lot in lots:
        require(type(lot) in (ListingLot, QuoteLot) and isinstance(lot_id(lot), UUID), "INVALID_LOT")
        require(
            all(type(n) is int and 0 < n <= 1_000_000 for n in (lot.stock_kg, lot.rate_paise_per_kg)),
            "INVALID_LOT",
        )
        require(type(lot.version) is int and lot.version > 0, "INVALID_LOT")
    require(len(set(map(lot_id, lots))) == len(lots), "DUPLICATE_LOT")
    qty, cost, legs = _select(target, cap, split, lots)
    available, full_cost, _ = _select(target, None, split, lots)
    selected = []
    for lot, kg in legs:
        field = "listing_id" if isinstance(lot, ListingLot) else "quote_id"
        selected.append(
            {
                field: lot_id(lot),
                "version": lot.version,
                "qty_kg": kg,
                "rate_paise_per_kg": lot.rate_paise_per_kg,
                "total_paise": kg * lot.rate_paise_per_kg,
            }
        )
    extra = max(0, full_cost - cap) if available == target and cap is not None else None
    suggestions = []
    if extra:
        suggestions.append("INCREASE_GOODS_BUDGET")
    if available < target:
        suggestions.append("REVIEW_SUPPLY_CONSTRAINTS")
    if 0 < qty < target:
        suggestions.append("REDUCE_QUANTITY")
    return {
        "qty_kg": qty,
        "total_paise": cost,
        "selected": selected,
        "shortage_kg": target - qty,
        "unused_budget_paise": None if cap is None else cap - cost,
        "supply_gap_kg": target - available,
        "budget_gap_kg": available - qty,
        "extra_budget_paise": extra,
        "suggestions": suggestions,
        "limitations": ["GOODS_ONLY", "NO_RESERVATION", "DIVISIBLE_WHOLE_KG"],
    }
