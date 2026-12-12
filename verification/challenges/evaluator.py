"""Parameterized challenge instantiation, oracle arithmetic binding, and result validation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.challenges.schema import (
    ALL_GATES,
    ChallengeScenario,
    ChallengeValidationError,
    load_and_validate_scenarios,
    validate_mentor_parameters,
)
from verification.oracle.models import (
    BudgetMode,
    CandidateRecord,
    GoalSpec,
    SourceKind,
    SplitMode,
    SupplierScope,
)
from verification.oracle.recovery import compute_recovery_preview
from verification.oracle.solver import plan_procurement


def _resolve_token(val: Any, params: Mapping[str, Any]) -> Any:
    if isinstance(val, str) and val.startswith("$"):
        key = val[1:]
        if key not in params:
            raise ChallengeValidationError(f"Unresolved template variable {val!r}")
        return params[key]
    return val


def instantiate_challenge(
    scenario: ChallengeScenario, overrides: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Instantiate a scenario with mentor-controlled variables and compute oracle expectations."""
    params = validate_mentor_parameters(scenario, overrides)
    computed_oracle: dict[str, Any] | None = None

    if scenario.oracle_template is not None:
        tmpl = scenario.oracle_template
        candidates: list[CandidateRecord] = []
        for idx, lot_spec in enumerate(tmpl.get("lots", [])):
            if lot_spec.get("enabled_var") is not None:
                enabled = bool(_resolve_token(lot_spec["enabled_var"], params))
                if not enabled:
                    continue
            candidates.append(
                CandidateRecord(
                    record_id=str(_resolve_token(lot_spec["lot_id"], params)),
                    supplier_id=str(_resolve_token(lot_spec["supplier_id"], params)),
                    source_kind=SourceKind(lot_spec.get("source_kind", "PUBLISHED_LISTING")),
                    status=str(lot_spec.get("status", "PUBLISHED")),
                    commodity=str(_resolve_token(lot_spec.get("commodity", "Tomato"), params)),
                    stock_kg=int(_resolve_token(lot_spec["stock_kg"], params)),
                    rate_paise_per_kg=int(_resolve_token(lot_spec["rate_paise_per_kg"], params)),
                    pack_type=str(lot_spec.get("pack_type", "DIVISIBLE_KG")),
                    unit=str(lot_spec.get("unit", "kg")),
                    version=int(lot_spec.get("version", 1)),
                )
            )

        g_spec = tmpl["goal"]
        b_mode = BudgetMode(str(_resolve_token(g_spec["budget_mode"], params)))
        b_paise = (
            int(_resolve_token(g_spec["budget_paise"], params))
            if b_mode == BudgetMode.CAPPED
            else None
        )
        sup_scope = SupplierScope(str(_resolve_token(g_spec.get("supplier_scope", "ANY"), params)))
        excl_raw = g_spec.get("excluded_supplier_ids", [])
        if isinstance(excl_raw, str) and excl_raw.startswith("$"):
            excl_ids = tuple(_resolve_token(excl_raw, params))
        else:
            excl_ids = tuple(str(_resolve_token(x, params)) for x in excl_raw)

        goal = GoalSpec(
            requested_kg=int(_resolve_token(g_spec["requested_kg"], params)),
            budget_mode=b_mode,
            budget_paise=b_paise,
            commodity=str(_resolve_token(g_spec.get("commodity", "Tomato"), params)),
            supplier_scope=sup_scope,
            excluded_supplier_ids=excl_ids,
            split_mode=SplitMode(str(_resolve_token(g_spec.get("split_mode", "MULTI_LOT"), params))),
        )
        plan = plan_procurement(candidates, goal)
        preview = compute_recovery_preview(candidates, goal)
        computed_oracle = {
            "status": plan.status,
            "executable": plan.executable,
            "requested_kg": plan.requested_kg,
            "allocated_kg": plan.allocated_kg,
            "total_cost_paise": plan.total_cost_paise,
            "shortfall_kg": plan.shortfall_kg,
            "unused_budget_paise": plan.unused_budget_paise,
            "allocations": plan.allocation_map(),
            "physical_shortfall_kg": preview.physical_shortfall_kg,
            "budget_shortfall_kg": preview.budget_shortfall_kg,
            "additional_budget_for_full_paise": preview.additional_budget_for_full_paise,
            "additional_budget_completes_goal": preview.additional_budget_completes_goal,
        }

    return {
        "scenario_id": scenario.scenario_id,
        "title": scenario.title,
        "product_role": scenario.product_role,
        "gates": list(scenario.gates),
        "resolved_parameters": params,
        "expected_oracle": computed_oracle,
        "definition_status": "VALIDATED",
        "execution_status": scenario.execution_status,
    }


def select_scenarios(
    scenarios: Sequence[ChallengeScenario],
    *,
    gate: str | None = None,
    role: str | None = None,
) -> list[ChallengeScenario]:
    """Filter challenge scenarios by acceptance gate or product role."""
    selected = list(scenarios)
    if gate is not None:
        selected = [s for s in selected if gate in s.gates]
    if role is not None:
        selected = [s for s in selected if s.product_role == role]
    return selected


def gate_coverage_report(scenarios: Sequence[ChallengeScenario]) -> dict[str, Any]:
    """Summarize gate coverage across G01-G11."""
    by_gate: dict[str, list[str]] = {g: [] for g in ALL_GATES}
    for s in scenarios:
        for g in s.gates:
            if g in by_gate:
                by_gate[g].append(s.scenario_id)
    return {
        "total_scenarios": len(scenarios),
        "gates_covered": sum(1 for v in by_gate.values() if v),
        "gates_missing": [g for g, v in by_gate.items() if not v],
        "scenarios_by_gate": by_gate,
        "execution_status": "NOT_RUN",
    }


def render_challenge_cards(scenarios: Sequence[ChallengeScenario]) -> str:
    """Render concise human-readable Markdown challenge cards for mentors."""
    lines = ["# MandiVoice Mentor Challenge Cards", ""]
    for s in scenarios:
        lines.append(f"## {s.scenario_id}: {s.title}")
        lines.append(
            f"- **Role:** {s.product_role} | **Gates:** {', '.join(s.gates)} | **Execution:** {s.execution_status}"
        )
        lines.append(f"- **Starting state:** {s.starting_state}")
        if s.mentor_variables:
            var_desc = ", ".join(
                f"`{k}` (default={v.get('default')})" for k, v in s.mentor_variables.items()
            )
            lines.append(f"- **Mentor variables:** {var_desc}")
        lines.append("- **Steps:**")
        for idx, step in enumerate(s.execution_steps, 1):
            lines.append(f"  {idx}. {step}")
        lines.append(f"- **Expected:** {s.expected_observable_result}")
        lines.append(f"- **Invariant:** {s.expected_invariant}")
        lines.append(f"- **Forbidden:** {s.forbidden_outcome}")
        lines.append("")
    return "\n".join(lines)


def evaluate_challenge_results(
    scenarios: Sequence[ChallengeScenario],
    raw_results: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate externally supplied C1 live challenge execution results."""
    entries = raw_results.get("results")
    if not isinstance(entries, list):
        raise ChallengeValidationError("Supplied challenge results must contain a 'results' list")

    scen_map = {s.scenario_id: s for s in scenarios}
    seen: set[str] = set()
    evaluated: list[dict[str, Any]] = []
    passed_count = 0
    failed_count = 0

    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ChallengeValidationError(f"results[{idx}] must be an object")
        sid = str(entry.get("scenario_id", "")).strip()
        if sid not in scen_map:
            raise ChallengeValidationError(f"Unknown scenario_id in results: {sid!r}")
        if sid in seen:
            raise ChallengeValidationError(f"Duplicate scenario_id in results: {sid!r}")
        seen.add(sid)

        scen = scen_map[sid]
        status = str(entry.get("status", "")).strip()
        if status not in ("PASS", "FAIL", "NOT_RUN", "BLOCKED"):
            raise ChallengeValidationError(f"{sid}: invalid status {status!r}")

        evidence = entry.get("evidence")
        if status in ("PASS", "FAIL") and (not isinstance(evidence, dict) or not evidence):
            raise ChallengeValidationError(
                f"{sid}: status {status} requires non-empty execution evidence"
            )

        overrides = entry.get("parameters")
        inst = instantiate_challenge(scen, overrides if isinstance(overrides, Mapping) else None)
        errors: list[str] = []

        if status == "PASS":
            forbidden_hit = entry.get("forbidden_outcomes_observed", [])
            if forbidden_hit:
                errors.append(f"Forbidden outcomes observed: {forbidden_hit}")
            if inst["expected_oracle"] is not None:
                actual_oracle = entry.get("observed_procurement")
                if not isinstance(actual_oracle, Mapping):
                    errors.append("Missing observed_procurement for oracle-backed scenario")
                else:
                    for key in ("allocated_kg", "total_cost_paise", "shortfall_kg"):
                        if actual_oracle.get(key) != inst["expected_oracle"][key]:
                            errors.append(
                                f"Oracle mismatch {key}: got {actual_oracle.get(key)!r}, expected {inst['expected_oracle'][key]!r}"
                            )
                    if (
                        "allocations" in actual_oracle
                        and actual_oracle["allocations"] != inst["expected_oracle"]["allocations"]
                    ):
                        errors.append(
                            f"Allocations mismatch: got {actual_oracle['allocations']!r}, expected {inst['expected_oracle']['allocations']!r}"
                        )

        final_status = "FAIL" if errors else status
        if final_status == "PASS":
            passed_count += 1
        elif final_status == "FAIL":
            failed_count += 1

        evaluated.append(
            {
                "scenario_id": sid,
                "reported_status": status,
                "validated_status": final_status,
                "errors": errors,
            }
        )

    return {
        "total_scenarios": len(scenarios),
        "reported_count": len(evaluated),
        "not_run_count": len(scenarios) - len(evaluated) + sum(1 for e in evaluated if e["validated_status"] == "NOT_RUN"),
        "passed_count": passed_count,
        "failed_count": failed_count,
        "results": evaluated,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Module 3 mentor challenge suite or evaluate live C1 results."
    )
    parser.add_argument("--gate", help="Filter scenarios by gate (e.g. G08)")
    parser.add_argument("--role", help="Filter scenarios by role (SELLER, BUYER, BOTH, ADVERSARIAL)")
    parser.add_argument("--cards", action="store_true", help="Print Markdown challenge cards")
    parser.add_argument("--results", type=Path, help="Optional JSON file with live C1 execution results")
    args = parser.parse_args(argv)

    scenarios = load_and_validate_scenarios()
    selected = select_scenarios(scenarios, gate=args.gate, role=args.role)

    if args.cards:
        print(render_challenge_cards(selected))
        return 0
    if args.results is not None:
        raw = json.loads(args.results.read_text(encoding="utf-8"))
        report = evaluate_challenge_results(scenarios, raw)
        print(json.dumps(report, indent=2))
        return 0 if report["failed_count"] == 0 else 1

    print(json.dumps(gate_coverage_report(selected), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
