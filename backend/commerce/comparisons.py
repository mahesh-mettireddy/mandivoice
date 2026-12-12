"""M09. Compare a single quantity under like terms. Missing costs remain unknown."""

from typing import Any, Literal

from shared.core import MAX_MONEY_PAISE, Body, Money, Principal, Qty, Rate, goods_total, require


class Comparison(Body):
    qty_kg: Qty
    rate_paise_per_kg: Rate
    expenses_paise: Money | None = None
    alternative_rate_paise_per_kg: Rate | None = None
    alternative_expenses_paise: Money | None = None


def compare(p: Principal, kind: Literal["seller", "buyer"], values: Comparison) -> dict[str, Any]:
    require(kind in ("seller", "buyer") and p.role == kind.upper(), "FORBIDDEN", 403)
    require(
        values.alternative_rate_paise_per_kg is not None or values.alternative_expenses_paise is None,
        "MISSING_RATE",
    )
    adjusted = "net_paise" if kind == "seller" else "expenditure_paise"

    def amounts(rate: int, expense: int | None) -> dict[str, Any]:
        gross = goods_total(values.qty_kg, rate)
        total = None if expense is None else gross + (-expense if kind == "seller" else expense)
        require(total is None or abs(total) <= MAX_MONEY_PAISE, "AMOUNT_LIMIT")
        return {"gross_paise": gross, adjusted: total, "expenses_paise": expense}

    result = amounts(values.rate_paise_per_kg, values.expenses_paise)
    if values.alternative_rate_paise_per_kg is not None:
        other = amounts(values.alternative_rate_paise_per_kg, values.alternative_expenses_paise)
        result["alternative"] = other
        result["difference_paise"] = other["gross_paise"] - result["gross_paise"]
        result["adjusted_difference_paise"] = (
            None
            if other[adjusted] is None or result[adjusted] is None
            else other[adjusted] - result[adjusted]
        )
    return result
