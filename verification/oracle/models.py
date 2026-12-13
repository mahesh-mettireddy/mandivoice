"""Strict domain models and C03 numeric validation for the procurement oracle."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any

# C03 technical bounds
MAX_QTY_KG = 1_000_000
MAX_RATE_PAISE = 1_000_000
MAX_MONEY_PAISE = 1_000_000_000_000
JS_MAX_SAFE_INTEGER = 9_007_199_254_740_991

# C08 / safety operational bounds
DEFAULT_MAX_CANDIDATES = 500
DEFAULT_MAX_EXHAUSTIVE_STATES = 2_000_000


class OracleValidationError(ValueError):
    """Raised when commercial inputs violate C03/C08 strict schema or bounds."""


class SearchBoundExceededError(RuntimeError):
    """Raised explicitly when exhaustive search exceeds its documented state bound."""


class BudgetMode(str, Enum):
    CAPPED = "CAPPED"
    UNLIMITED = "UNLIMITED"
    UNKNOWN = "UNKNOWN"


class SplitMode(str, Enum):
    MULTI_LOT = "MULTI_LOT"
    SINGLE_LOT = "SINGLE_LOT"
    UNDECIDED = "UNDECIDED"


class SupplierScope(str, Enum):
    ANY = "ANY"
    ONLY = "ONLY"
    EXCLUDE = "EXCLUDE"


class SourceKind(str, Enum):
    PUBLISHED_LISTING = "PUBLISHED_LISTING"
    PRIVATE_QUOTE = "PRIVATE_QUOTE"
    MARKET_OBSERVATION = "MARKET_OBSERVATION"


def require_strict_int(
    value: Any,
    field_name: str,
    *,
    min_value: int = 0,
    max_value: int | None = None,
) -> int:
    """Validate that value is a genuine int (not bool/float/str) within [min_value, max_value]."""
    if isinstance(value, bool):
        raise OracleValidationError(f"{field_name}: boolean cannot masquerade as integer")
    if not isinstance(value, int):
        raise OracleValidationError(
            f"{field_name}: expected integer, got {type(value).__name__}"
        )
    if value < min_value:
        raise OracleValidationError(
            f"{field_name}: value {value} below minimum {min_value}"
        )
    if max_value is not None and value > max_value:
        raise OracleValidationError(
            f"{field_name}: value {value} exceeds maximum {max_value}"
        )
    if value > JS_MAX_SAFE_INTEGER:
        raise OracleValidationError(
            f"{field_name}: value {value} exceeds JS_MAX_SAFE_INTEGER"
        )
    return value


def check_money_product(qty_kg: int, rate_paise_per_kg: int, context: str = "line_total") -> int:
    """Compute exact integer paise total and enforce C03 multiplication bounds."""
    total = qty_kg * rate_paise_per_kg
    if total > MAX_MONEY_PAISE or total > JS_MAX_SAFE_INTEGER:
        raise OracleValidationError(
            f"{context}: product {qty_kg} * {rate_paise_per_kg} = {total} exceeds C03 money bound"
        )
    return total


def parse_rupees_to_paise(raw_value: str | int) -> int:
    """Convert rupee decimal string (<=2 decimals) or int rupees to exact integer paise per C03."""
    if isinstance(raw_value, bool) or isinstance(raw_value, float):
        raise OracleValidationError("Rupee input must be decimal string or int, not bool/float")
    if isinstance(raw_value, int):
        paise = raw_value * 100
        return require_strict_int(paise, "paise", min_value=0, max_value=MAX_MONEY_PAISE)
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise OracleValidationError("Rupee string must be non-empty")
    text = raw_value.strip()
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise OracleValidationError(f"Invalid decimal rupee string: {raw_value!r}") from exc
    if not dec.is_finite() or dec < 0:
        raise OracleValidationError(f"Rupee amount must be finite and nonnegative: {raw_value!r}")
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise OracleValidationError(f"Rupee amount cannot exceed 2 decimal places: {raw_value!r}")
    paise_dec = dec * Decimal(100)
    if paise_dec != int(paise_dec):
        raise OracleValidationError(f"Rupee amount does not convert to whole paise: {raw_value!r}")
    return require_strict_int(int(paise_dec), "paise", min_value=0, max_value=MAX_MONEY_PAISE)


def convert_qty_to_whole_kg(raw_value: str | int, unit: str) -> int:
    """Convert exact Decimal quantity in kg or quintal to whole kg; reject fractional kg or packs."""
    if isinstance(raw_value, bool) or isinstance(raw_value, float):
        raise OracleValidationError("Quantity input must be decimal string or int, not bool/float")
    if unit not in ("kg", "quintal"):
        raise OracleValidationError(f"Unsupported executable unit: {unit!r}")
    try:
        dec = Decimal(str(raw_value).strip()) if isinstance(raw_value, str) else Decimal(raw_value)
    except InvalidOperation as exc:
        raise OracleValidationError(f"Invalid quantity: {raw_value!r}") from exc
    if not dec.is_finite() or dec <= 0:
        raise OracleValidationError(f"Executable quantity must be positive: {raw_value!r}")
    kg_dec = dec * Decimal(100) if unit == "quintal" else dec
    if kg_dec != kg_dec.to_integral_value():
        raise OracleValidationError(f"Fractional kg rejected for executable plan: {kg_dec}")
    return require_strict_int(int(kg_dec), "qty_kg", min_value=1, max_value=MAX_QTY_KG)


def _require_non_empty_str(val: Any, field_name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise OracleValidationError(f"{field_name}: must be a non-empty string")
    return val.strip()


@dataclass(frozen=True)
class ExecutableLot:
    """An eligible, whole-kg divisible published marketplace lot for the math oracle."""

    lot_id: str
    supplier_id: str
    stock_kg: int
    rate_paise_per_kg: int
    version: int = 1
    unit: str = "kg"
    pack_type: str = "DIVISIBLE_KG"
    source_kind: SourceKind = SourceKind.PUBLISHED_LISTING

    def __post_init__(self) -> None:
        _require_non_empty_str(self.lot_id, "lot_id")
        _require_non_empty_str(self.supplier_id, "supplier_id")
        require_strict_int(self.stock_kg, f"{self.lot_id}.stock_kg", min_value=1, max_value=MAX_QTY_KG)
        require_strict_int(
            self.rate_paise_per_kg,
            f"{self.lot_id}.rate_paise_per_kg",
            min_value=1,
            max_value=MAX_RATE_PAISE,
        )
        require_strict_int(self.version, f"{self.lot_id}.version", min_value=1)
        if self.unit != "kg":
            raise OracleValidationError(
                f"{self.lot_id}.unit: executable solver accepts 'kg' only, got {self.unit!r}"
            )
        if self.pack_type != "DIVISIBLE_KG":
            raise OracleValidationError(
                f"{self.lot_id}.pack_type: unsupported pack type {self.pack_type!r}"
            )
        if self.source_kind != SourceKind.PUBLISHED_LISTING:
            raise OracleValidationError(
                f"{self.lot_id}.source_kind: non-executable source {self.source_kind.value!r} cannot enter marketplace allocator"
            )
        check_money_product(self.stock_kg, self.rate_paise_per_kg, f"{self.lot_id}.max_value")


@dataclass(frozen=True)
class QuoteLot:
    """A private buyer quotation row; strictly isolated from marketplace executable offers."""

    quote_row_id: str
    supplier_label: str
    stock_kg: int
    rate_paise_per_kg: int
    version: int = 1
    confirmed: bool = True
    unit: str = "kg"
    pack_type: str = "DIVISIBLE_KG"
    source_kind: SourceKind = SourceKind.PRIVATE_QUOTE

    def __post_init__(self) -> None:
        _require_non_empty_str(self.quote_row_id, "quote_row_id")
        _require_non_empty_str(self.supplier_label, "supplier_label")
        require_strict_int(
            self.stock_kg, f"{self.quote_row_id}.stock_kg", min_value=1, max_value=MAX_QTY_KG
        )
        require_strict_int(
            self.rate_paise_per_kg,
            f"{self.quote_row_id}.rate_paise_per_kg",
            min_value=1,
            max_value=MAX_RATE_PAISE,
        )
        require_strict_int(self.version, f"{self.quote_row_id}.version", min_value=1)
        if not isinstance(self.confirmed, bool):
            raise OracleValidationError("confirmed must be bool")
        if self.unit != "kg" or self.pack_type != "DIVISIBLE_KG":
            raise OracleValidationError(
                f"{self.quote_row_id}: unsupported unit/pack_type ({self.unit!r}, {self.pack_type!r})"
            )
        if self.source_kind != SourceKind.PRIVATE_QUOTE:
            raise OracleValidationError("QuoteLot requires PRIVATE_QUOTE source_kind")
        check_money_product(self.stock_kg, self.rate_paise_per_kg, f"{self.quote_row_id}.max_value")


@dataclass(frozen=True)
class CandidateRecord:
    """Raw candidate listing / quote / observation prior to eligibility classification."""

    record_id: str
    supplier_id: str
    source_kind: SourceKind
    status: str  # PUBLISHED, DRAFT, CLOSED, SOLD_OUT, EXPIRED, etc.
    commodity: str
    stock_kg: int
    rate_paise_per_kg: int
    version: int = 1
    variety: str | None = None
    grade: str | None = None
    grade_verified: bool = False
    locality: str | None = None
    pickup_supported: bool | None = None
    ready_on: date | None = None
    available_until: datetime | None = None
    unit: str = "kg"
    pack_type: str = "DIVISIBLE_KG"

    def __post_init__(self) -> None:
        _require_non_empty_str(self.record_id, "record_id")
        _require_non_empty_str(self.supplier_id, "supplier_id")
        _require_non_empty_str(self.status, "status")
        _require_non_empty_str(self.commodity, "commodity")
        require_strict_int(self.stock_kg, f"{self.record_id}.stock_kg", min_value=0, max_value=MAX_QTY_KG)
        require_strict_int(
            self.rate_paise_per_kg,
            f"{self.record_id}.rate_paise_per_kg",
            min_value=0,
            max_value=MAX_RATE_PAISE,
        )
        require_strict_int(self.version, f"{self.record_id}.version", min_value=1)


@dataclass(frozen=True)
class GoalSpec:
    """Buyer procurement goal snapshot for eligibility classification and planning."""

    requested_kg: int
    budget_mode: BudgetMode
    budget_paise: int | None = None
    commodity: str = "Tomato"
    variety: str | None = None
    accepted_grades: tuple[str, ...] | None = None  # None = buyer has not confirmed grade policy
    allow_seller_declared_grade: bool = True
    allowed_localities: tuple[str, ...] | None = None
    needed_by: date | None = None
    require_pickup: bool = False
    supplier_scope: SupplierScope = SupplierScope.ANY
    allowed_supplier_ids: tuple[str, ...] = ()
    excluded_supplier_ids: tuple[str, ...] = ()
    split_mode: SplitMode = SplitMode.MULTI_LOT

    def __post_init__(self) -> None:
        require_strict_int(self.requested_kg, "requested_kg", min_value=0, max_value=MAX_QTY_KG)
        _require_non_empty_str(self.commodity, "commodity")
        if self.budget_mode == BudgetMode.CAPPED:
            if self.budget_paise is None:
                raise OracleValidationError("budget_paise is required when budget_mode is CAPPED")
            require_strict_int(
                self.budget_paise, "budget_paise", min_value=0, max_value=MAX_MONEY_PAISE
            )
        elif self.budget_mode in (BudgetMode.UNLIMITED, BudgetMode.UNKNOWN):
            if self.budget_paise is not None:
                raise OracleValidationError(
                    f"budget_paise must be None when budget_mode is {self.budget_mode.value}"
                )
        else:
            raise OracleValidationError(f"Unsupported budget_mode: {self.budget_mode!r}")

        if self.supplier_scope == SupplierScope.ONLY and not self.allowed_supplier_ids:
            raise OracleValidationError("allowed_supplier_ids required when supplier_scope is ONLY")


@dataclass(frozen=True)
class SelectedAllocation:
    lot_id: str
    supplier_id: str
    allocated_kg: int
    rate_paise_per_kg: int
    line_cost_paise: int
    version: int


@dataclass(frozen=True)
class OraclePlanResult:
    """Deterministic output from the independent procurement reference oracle."""

    status: str  # OPTIMAL, PARTIAL_OR_SHORTFALL, NEEDS_BUDGET_CONFIRMATION, NO_SUPPLY, ZERO_TARGET
    executable: bool
    requested_kg: int
    budget_mode: BudgetMode
    budget_paise: int | None
    split_mode: SplitMode
    allocated_kg: int
    total_cost_paise: int
    lot_count: int
    shortfall_kg: int
    unused_budget_paise: int | None
    allocations: tuple[SelectedAllocation, ...]
    considered_lot_ids: tuple[str, ...]
    equally_optimal_count: int
    canonical_tie_rule: str
    explored_states: int
    requires_split_confirmation: bool = False
    requires_partial_consent: bool = False
    bounded_subset: bool = False
    globally_optimal_claimed: bool = True
    limitations: tuple[str, ...] = field(default_factory=tuple)

    def allocation_map(self) -> dict[str, int]:
        return {item.lot_id: item.allocated_kg for item in self.allocations}
