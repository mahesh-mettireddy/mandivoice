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
    OracleValidationError,
    SourceKind,
    SplitMode,
    SupplierScope,
    require_strict_int,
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


def _strict_bool(val: Any, name: str) -> bool:
    if not isinstance(val, bool):
        raise ChallengeValidationError(f"{name}: expected strict bool, got {type(val).__name__}")
    return val


def _strict_int(val: Any, name: str, *, min_value: int = 0) -> int:
    try:
        return require_strict_int(val, name, min_value=min_value)
    except OracleValidationError as exc:
        raise ChallengeValidationError(str(exc)) from exc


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
                enabled = _strict_bool(
                    _resolve_token(lot_spec["enabled_var"], params),
                    f"lots[{idx}].enabled_var",
                )
                if not enabled:
                    continue
            lot_id = _resolve_token(lot_spec["lot_id"], params)
            sup_id = _resolve_token(lot_spec["supplier_id"], params)
            commodity = _resolve_token(lot_spec.get("commodity", "Tomato"), params)
            stock_kg = _strict_int(
                _resolve_token(lot_spec["stock_kg"], params), f"lots[{idx}].stock_kg", min_value=0
            )
            rate = _strict_int(
                _resolve_token(lot_spec["rate_paise_per_kg"], params),
                f"lots[{idx}].rate_paise_per_kg",
                min_value=1,
            )
            version = _strict_int(lot_spec.get("version", 1), f"lots[{idx}].version", min_value=1)
            candidates.append(
                CandidateRecord(
                    record_id=str(lot_id),
                    supplier_id=str(sup_id),
                    source_kind=SourceKind(lot_spec.get("source_kind", "PUBLISHED_LISTING")),
                    status=str(lot_spec.get("status", "PUBLISHED")),
                    commodity=str(commodity),
                    stock_kg=stock_kg,
                    rate_paise_per_kg=rate,
                    pack_type=str(lot_spec.get("pack_type", "DIVISIBLE_KG")),
                    unit=str(lot_spec.get("unit", "kg")),
                    version=version,
                )
            )

        g_spec = tmpl["goal"]
        b_mode = BudgetMode(str(_resolve_token(g_spec["budget_mode"], params)))
        b_paise = (
            _strict_int(_resolve_token(g_spec["budget_paise"], params), "goal.budget_paise", min_value=0)
            if b_mode == BudgetMode.CAPPED
            else None
        )
        sup_scope_raw = _resolve_token(g_spec.get("supplier_scope", "ANY"), params)
        if sup_scope_raw not in {m.value for m in SupplierScope}:
            raise ChallengeValidationError(f"Invalid supplier_scope {sup_scope_raw!r}")
        sup_scope = SupplierScope(sup_scope_raw)

        excl_raw = g_spec.get("excluded_supplier_ids", [])
        if isinstance(excl_raw, str) and excl_raw.startswith("$"):
            resolved_excl = _resolve_token(excl_raw, params)
            if not isinstance(resolved_excl, list) or not all(
                isinstance(x, str) and x.strip() for x in resolved_excl
            ):
                raise ChallengeValidationError("excluded_supplier_ids must be list of strings")
            excl_ids = tuple(resolved_excl)
        else:
            excl_ids = tuple(str(_resolve_token(x, params)) for x in excl_raw)

        req_kg = _strict_int(
            _resolve_token(g_spec["requested_kg"], params), "goal.requested_kg", min_value=0
        )
        split_mode_raw = _resolve_token(g_spec.get("split_mode", "MULTI_LOT"), params)
        goal = GoalSpec(
            requested_kg=req_kg,
            budget_mode=b_mode,
            budget_paise=b_paise,
            commodity=str(_resolve_token(g_spec.get("commodity", "Tomato"), params)),
            supplier_scope=sup_scope,
            excluded_supplier_ids=excl_ids,
            split_mode=SplitMode(str(split_mode_raw)),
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


def _validate_scenario_evidence(
    scen: ChallengeScenario, evidence: Mapping[str, Any]
) -> list[str]:
    """Verify scenario-specific evidence fields, strict types, and invariant predicates."""
    errors: list[str] = []
    req_fields = scen.evidence_schema.get("required_fields", {})
    for fname, rule in req_fields.items():
        if fname not in evidence:
            errors.append(f"Missing required evidence field {fname!r}")
            continue
        val = evidence[fname]
        ftype = rule["type"]
        if ftype == "str":
            if not isinstance(val, str) or not val.strip():
                errors.append(f"Evidence {fname!r} must be a non-empty string")
                continue
        elif ftype == "int":
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append(f"Evidence {fname!r} must be strict int, got {type(val).__name__}")
                continue
            if "min" in rule and val < rule["min"]:
                errors.append(f"Evidence {fname!r}={val} < min {rule['min']}")
            if "max" in rule and val > rule["max"]:
                errors.append(f"Evidence {fname!r}={val} > max {rule['max']}")
        elif ftype == "bool":
            if not isinstance(val, bool):
                errors.append(f"Evidence {fname!r} must be strict bool, got {type(val).__name__}")
                continue
        elif ftype == "list":
            if not isinstance(val, list):
                errors.append(f"Evidence {fname!r} must be list")
                continue
            if "min_length" in rule and len(val) < rule["min_length"]:
                errors.append(
                    f"Evidence {fname!r} length {len(val)} < min_length {rule['min_length']}"
                )
        elif ftype == "dict":
            if not isinstance(val, Mapping) or not val:
                errors.append(f"Evidence {fname!r} must be a non-empty object")
                continue

        if "equals" in rule and (
            val != rule["equals"] or type(val) is not type(rule["equals"])
        ):
            errors.append(f"Evidence {fname!r}={val!r} != required {rule['equals']!r}")
        if "in" in rule and val not in rule["in"]:
            errors.append(f"Evidence {fname!r}={val!r} not in allowed {rule['in']!r}")

    return errors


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
    if not isinstance(raw_results, Mapping):
        raise ChallengeValidationError("Supplied challenge results must be a JSON object")
    entries = raw_results.get("results")
    if not isinstance(entries, list) or not entries:
        raise ChallengeValidationError(
            "Supplied challenge results must contain a non-empty 'results' list"
        )

    scen_map = {s.scenario_id: s for s in scenarios}
    seen: set[str] = set()
    evaluated: list[dict[str, Any]] = []
    passed_count = 0
    failed_count = 0
    blocked_count = 0
    explicit_not_run = 0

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
        if status in ("PASS", "FAIL") and (not isinstance(evidence, Mapping) or not evidence):
            raise ChallengeValidationError(
                f"{sid}: status {status} requires non-empty execution evidence"
            )

        overrides = entry.get("parameters")
        inst = instantiate_challenge(
            scen, overrides if isinstance(overrides, Mapping) else None
        )
        errors: list[str] = []

        if status == "PASS":
            forbidden_hit = entry.get("forbidden_outcomes_observed", [])
            if not isinstance(forbidden_hit, list):
                errors.append("forbidden_outcomes_observed must be a list")
            elif forbidden_hit:
                errors.append(f"Forbidden outcomes observed: {forbidden_hit}")

            # Scenario-specific structured evidence verification (CH-01, CH-04)
            assert isinstance(evidence, Mapping)
            errors.extend(_validate_scenario_evidence(scen, evidence))

            # Comprehensive oracle-backed verification (CH-03)
            if inst["expected_oracle"] is not None:
                exp = inst["expected_oracle"]
                actual_oracle = entry.get("observed_procurement")
                if not isinstance(actual_oracle, Mapping):
                    errors.append("Missing observed_procurement for oracle-backed scenario")
                else:
                    required_keys = [
                        "executable",
                        "allocated_kg",
                        "total_cost_paise",
                        "shortfall_kg",
                        "unused_budget_paise",
                        "allocations",
                    ]
                    if scen.oracle_template and scen.oracle_template.get("require_recovery_fields"):
                        required_keys.extend(
                            [
                                "physical_shortfall_kg",
                                "budget_shortfall_kg",
                                "additional_budget_for_full_paise",
                                "additional_budget_completes_goal",
                            ]
                        )
                    for key in required_keys:
                        if key not in actual_oracle:
                            errors.append(f"Missing observed_procurement.{key!r}")
                        elif actual_oracle.get(key) != exp[key] or type(actual_oracle.get(key)) is not type(exp[key]):
                            errors.append(
                                f"Oracle mismatch {key}: got {actual_oracle.get(key)!r}, expected {exp[key]!r}"
                            )

        final_status = "FAIL" if errors else status
        if final_status == "PASS":
            passed_count += 1
        elif final_status == "FAIL":
            failed_count += 1
        elif final_status == "BLOCKED":
            blocked_count += 1
        elif final_status == "NOT_RUN":
            explicit_not_run += 1

        evaluated.append(
            {
                "scenario_id": sid,
                "reported_status": status,
                "validated_status": final_status,
                "errors": errors,
            }
        )

    missing_scenarios = [s.scenario_id for s in scenarios if s.scenario_id not in seen]
    total_not_run = len(missing_scenarios) + explicit_not_run
    partial_coverage = len(missing_scenarios) > 0 or explicit_not_run > 0
    suite_accepted = (
        not partial_coverage
        and blocked_count == 0
        and failed_count == 0
        and passed_count == len(scenarios)
    )

    return {
        "total_scenarios": len(scenarios),
        "reported_count": len(evaluated),
        "missing_scenario_ids": missing_scenarios,
        "not_run_count": total_not_run,
        "blocked_count": blocked_count,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "partial_coverage": partial_coverage,
        "suite_accepted": suite_accepted,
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
        return 0 if report["suite_accepted"] else 1

    print(json.dumps(gate_coverage_report(selected), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
