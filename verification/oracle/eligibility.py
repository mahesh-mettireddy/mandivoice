"""Three-bucket eligibility classification and quote/market isolation (C08/G05)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from verification.oracle.models import (
    DEFAULT_MAX_CANDIDATES,
    CandidateRecord,
    ExecutableLot,
    GoalSpec,
    OracleValidationError,
    SourceKind,
)


class EligibilityBucket(str, Enum):
    COMPATIBLE = "COMPATIBLE"
    UNKNOWN = "UNKNOWN"
    EXCLUDED = "EXCLUDED"


class ExclusionReason(str, Enum):
    NON_EXECUTABLE_SOURCE = "NON_EXECUTABLE_SOURCE"
    NOT_PUBLISHED = "NOT_PUBLISHED"
    EXPIRED_LISTING = "EXPIRED_LISTING"
    ZERO_STOCK = "ZERO_STOCK"
    NON_POSITIVE_RATE = "NON_POSITIVE_RATE"
    UNSUPPORTED_FIXED_PACK = "UNSUPPORTED_FIXED_PACK"
    UNSUPPORTED_UNIT = "UNSUPPORTED_UNIT"
    INCOMPATIBLE_COMMODITY = "INCOMPATIBLE_COMMODITY"
    INCOMPATIBLE_VARIETY = "INCOMPATIBLE_VARIETY"
    INCOMPATIBLE_GRADE = "INCOMPATIBLE_GRADE"
    SUPPLIER_EXCLUDED = "SUPPLIER_EXCLUDED"
    SUPPLIER_NOT_IN_ALLOWLIST = "SUPPLIER_NOT_IN_ALLOWLIST"
    OUTSIDE_SOURCING_AREA = "OUTSIDE_SOURCING_AREA"
    PICKUP_UNSUPPORTED = "PICKUP_UNSUPPORTED"
    READY_DATE_AFTER_NEEDED_BY = "READY_DATE_AFTER_NEEDED_BY"


class UnknownReason(str, Enum):
    UNKNOWN_VARIETY = "UNKNOWN_VARIETY"
    UNKNOWN_GRADE = "UNKNOWN_GRADE"
    UNVERIFIED_SELLER_DECLARED_GRADE = "UNVERIFIED_SELLER_DECLARED_GRADE"
    UNKNOWN_LOCALITY = "UNKNOWN_LOCALITY"
    UNKNOWN_PICKUP = "UNKNOWN_PICKUP"
    UNKNOWN_READINESS = "UNKNOWN_READINESS"


@dataclass(frozen=True)
class ClassifiedCandidate:
    record: CandidateRecord
    bucket: EligibilityBucket
    reasons: tuple[str, ...]
    executable_lot: ExecutableLot | None = None


@dataclass(frozen=True)
class EligibilityReport:
    compatible: tuple[ClassifiedCandidate, ...]
    unknown: tuple[ClassifiedCandidate, ...]
    excluded: tuple[ClassifiedCandidate, ...]
    executable_lots: tuple[ExecutableLot, ...]
    total_considered: int
    candidate_bound: int
    candidate_bound_exceeded: bool
    globally_optimal_claimed: bool

    def by_record_id(self, record_id: str) -> ClassifiedCandidate | None:
        for group in (self.compatible, self.unknown, self.excluded):
            for item in group:
                if item.record.record_id == record_id:
                    return item
        return None


def _norm(text: str | None) -> str:
    return (text or "").strip().casefold()


def classify_candidates(
    candidates: list[CandidateRecord] | tuple[CandidateRecord, ...],
    goal: GoalSpec,
    *,
    reference_time: datetime | None = None,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
) -> EligibilityReport:
    """Classify raw candidate records into COMPATIBLE, UNKNOWN, and EXCLUDED buckets.

    Market observations and private quotes are strictly isolated as non-executable.
    Unknown attributes are never silently accepted as verified compatibility.
    """
    if max_candidates <= 0:
        raise OracleValidationError("max_candidates must be positive")

    seen_ids: set[str] = set()
    compatible: list[ClassifiedCandidate] = []
    unknown: list[ClassifiedCandidate] = []
    excluded: list[ClassifiedCandidate] = []

    allowed_localities = (
        {_norm(loc) for loc in goal.allowed_localities}
        if goal.allowed_localities is not None
        else None
    )
    accepted_grades = (
        {_norm(g) for g in goal.accepted_grades}
        if goal.accepted_grades is not None
        else None
    )
    excluded_suppliers = set(goal.excluded_supplier_ids)
    allowed_suppliers = set(goal.allowed_supplier_ids)

    for rec in candidates:
        if rec.record_id in seen_ids:
            raise OracleValidationError(f"Duplicate candidate record_id: {rec.record_id!r}")
        seen_ids.add(rec.record_id)

        excl_reasons: list[str] = []
        unk_reasons: list[str] = []

        # 1. Source isolation: quotes and market observations never enter executable supply.
        if rec.source_kind != SourceKind.PUBLISHED_LISTING:
            excl_reasons.append(ExclusionReason.NON_EXECUTABLE_SOURCE.value)

        # 2. Listing lifecycle and availability
        if rec.status.strip().upper() != "PUBLISHED":
            excl_reasons.append(ExclusionReason.NOT_PUBLISHED.value)
        if (
            reference_time is not None
            and rec.available_until is not None
            and rec.available_until <= reference_time
        ):
            excl_reasons.append(ExclusionReason.EXPIRED_LISTING.value)
        if rec.stock_kg <= 0:
            excl_reasons.append(ExclusionReason.ZERO_STOCK.value)
        if rec.rate_paise_per_kg <= 0:
            excl_reasons.append(ExclusionReason.NON_POSITIVE_RATE.value)

        # 3. Unit / fixed-pack boundaries
        if rec.pack_type != "DIVISIBLE_KG":
            excl_reasons.append(ExclusionReason.UNSUPPORTED_FIXED_PACK.value)
        if rec.unit != "kg":
            excl_reasons.append(ExclusionReason.UNSUPPORTED_UNIT.value)

        # 4. Commodity & variety policy
        if _norm(rec.commodity) != _norm(goal.commodity):
            excl_reasons.append(ExclusionReason.INCOMPATIBLE_COMMODITY.value)
        if goal.variety is not None:
            if rec.variety is None or not rec.variety.strip():
                unk_reasons.append(UnknownReason.UNKNOWN_VARIETY.value)
            elif _norm(rec.variety) != _norm(goal.variety):
                excl_reasons.append(ExclusionReason.INCOMPATIBLE_VARIETY.value)

        # 5. Supplier scope (private allowlist / exclusions apply to all lots of supplier)
        if goal.supplier_scope.value == "EXCLUDE" and rec.supplier_id in excluded_suppliers:
            excl_reasons.append(ExclusionReason.SUPPLIER_EXCLUDED.value)
        elif goal.supplier_scope.value == "ONLY" and rec.supplier_id not in allowed_suppliers:
            excl_reasons.append(ExclusionReason.SUPPLIER_NOT_IN_ALLOWLIST.value)

        # 6. Sourcing locality
        if allowed_localities is not None:
            if rec.locality is None or not rec.locality.strip():
                unk_reasons.append(UnknownReason.UNKNOWN_LOCALITY.value)
            elif _norm(rec.locality) not in allowed_localities:
                excl_reasons.append(ExclusionReason.OUTSIDE_SOURCING_AREA.value)

        # 7. Pickup & ready date
        if goal.require_pickup:
            if rec.pickup_supported is None:
                unk_reasons.append(UnknownReason.UNKNOWN_PICKUP.value)
            elif not rec.pickup_supported:
                excl_reasons.append(ExclusionReason.PICKUP_UNSUPPORTED.value)

        if goal.needed_by is not None:
            if rec.ready_on is None:
                unk_reasons.append(UnknownReason.UNKNOWN_READINESS.value)
            elif rec.ready_on > goal.needed_by:
                excl_reasons.append(ExclusionReason.READY_DATE_AFTER_NEEDED_BY.value)

        # 8. Grade policy (seller-declared grade is not verified)
        if accepted_grades is not None:
            if rec.grade is None or not rec.grade.strip():
                unk_reasons.append(UnknownReason.UNKNOWN_GRADE.value)
            elif _norm(rec.grade) not in accepted_grades:
                excl_reasons.append(ExclusionReason.INCOMPATIBLE_GRADE.value)
            elif not rec.grade_verified and not goal.allow_seller_declared_grade:
                unk_reasons.append(UnknownReason.UNVERIFIED_SELLER_DECLARED_GRADE.value)
        elif not goal.allow_seller_declared_grade and not rec.grade_verified:
            unk_reasons.append(UnknownReason.UNVERIFIED_SELLER_DECLARED_GRADE.value)

        if excl_reasons:
            excluded.append(
                ClassifiedCandidate(
                    record=rec,
                    bucket=EligibilityBucket.EXCLUDED,
                    reasons=tuple(excl_reasons),
                    executable_lot=None,
                )
            )
        elif unk_reasons:
            unknown.append(
                ClassifiedCandidate(
                    record=rec,
                    bucket=EligibilityBucket.UNKNOWN,
                    reasons=tuple(unk_reasons),
                    executable_lot=None,
                )
            )
        else:
            lot = ExecutableLot(
                lot_id=rec.record_id,
                supplier_id=rec.supplier_id,
                stock_kg=rec.stock_kg,
                rate_paise_per_kg=rec.rate_paise_per_kg,
                version=rec.version,
                unit=rec.unit,
                pack_type=rec.pack_type,
                source_kind=rec.source_kind,
            )
            compatible.append(
                ClassifiedCandidate(
                    record=rec,
                    bucket=EligibilityBucket.COMPATIBLE,
                    reasons=(),
                    executable_lot=lot,
                )
            )

    bound_exceeded = len(compatible) > max_candidates
    bounded_compatible = compatible[:max_candidates] if bound_exceeded else compatible
    executable_lots = tuple(
        item.executable_lot for item in bounded_compatible if item.executable_lot is not None
    )

    return EligibilityReport(
        compatible=tuple(compatible),
        unknown=tuple(unknown),
        excluded=tuple(excluded),
        executable_lots=executable_lots,
        total_considered=len(candidates),
        candidate_bound=max_candidates,
        candidate_bound_exceeded=bound_exceeded,
        globally_optimal_claimed=not bound_exceeded,
    )
