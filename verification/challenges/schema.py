"""Schema and coverage validation for Module 3 parameterized mentor challenges."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.oracle.models import (
    MAX_MONEY_PAISE,
    MAX_QTY_KG,
    MAX_RATE_PAISE,
    OracleValidationError,
    SupplierScope,
    require_strict_int,
)
from verification.voice.schema import load_and_validate_corpus

ALL_GATES = tuple(f"G{i:02d}" for i in range(1, 12))
ALLOWED_ROLES = frozenset({"SELLER", "BUYER", "BOTH", "ADVERSARIAL"})
ALLOWED_EXEC_STATUSES = frozenset({"NOT_RUN", "PASS", "FAIL", "BLOCKED"})
ALLOWED_EVIDENCE_TYPES = frozenset({"str", "int", "bool", "list", "dict"})


class ChallengeValidationError(ValueError):
    """Raised when a challenge scenario definition or parameter override is invalid."""


@dataclass(frozen=True)
class ChallengeScenario:
    scenario_id: str
    title: str
    category: str
    product_role: str
    gates: tuple[str, ...]
    clauses: tuple[str, ...]
    starting_state: str
    setup_prerequisites: tuple[str, ...]
    mentor_variables: dict[str, dict[str, Any]]
    oracle_template: dict[str, Any] | None
    voice_fixture_refs: tuple[str, ...]
    execution_steps: tuple[str, ...]
    expected_observable_result: str
    expected_invariant: str
    forbidden_outcome: str
    application_dependency: str
    evidence_required: tuple[str, ...]
    evidence_schema: dict[str, Any]
    execution_status: str


def _req_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ChallengeValidationError(f"{name}: must be a non-empty string")
    return val.strip()


def _req_str_list(val: Any, name: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(val, list) or (not allow_empty and not val):
        raise ChallengeValidationError(f"{name}: must be a list of strings")
    out: list[str] = []
    for i, item in enumerate(val):
        out.append(_req_str(item, f"{name}[{i}]"))
    return tuple(out)


def validate_mentor_parameters(
    scenario: ChallengeScenario, overrides: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Validate and merge mentor-controlled variable overrides against strict schema bounds."""
    resolved: dict[str, Any] = {}
    ov = overrides or {}
    if not isinstance(ov, Mapping):
        raise ChallengeValidationError("overrides must be a mapping")
    for k in ov:
        if k not in scenario.mentor_variables:
            raise ChallengeValidationError(
                f"{scenario.scenario_id}: unknown mentor variable override {k!r}"
            )

    for var_name, spec in scenario.mentor_variables.items():
        val = ov[var_name] if var_name in ov else spec.get("default")
        vtype = spec.get("type")
        if vtype == "int_kg":
            min_v = spec.get("min", 0)
            max_v = spec.get("max", MAX_QTY_KG)
            try:
                resolved[var_name] = require_strict_int(
                    val, f"{scenario.scenario_id}.{var_name}", min_value=min_v, max_value=max_v
                )
            except OracleValidationError as exc:
                raise ChallengeValidationError(str(exc)) from exc
        elif vtype == "int_rate_paise":
            min_v = spec.get("min", 1)
            max_v = spec.get("max", MAX_RATE_PAISE)
            try:
                resolved[var_name] = require_strict_int(
                    val, f"{scenario.scenario_id}.{var_name}", min_value=min_v, max_value=max_v
                )
            except OracleValidationError as exc:
                raise ChallengeValidationError(str(exc)) from exc
        elif vtype == "int_money_paise":
            min_v = spec.get("min", 0)
            max_v = spec.get("max", MAX_MONEY_PAISE)
            try:
                resolved[var_name] = require_strict_int(
                    val, f"{scenario.scenario_id}.{var_name}", min_value=min_v, max_value=max_v
                )
            except OracleValidationError as exc:
                raise ChallengeValidationError(str(exc)) from exc
        elif vtype == "int":
            min_v = spec.get("min", 0)
            max_v = spec.get("max", 10_000)
            try:
                resolved[var_name] = require_strict_int(
                    val, f"{scenario.scenario_id}.{var_name}", min_value=min_v, max_value=max_v
                )
            except OracleValidationError as exc:
                raise ChallengeValidationError(str(exc)) from exc
        elif vtype == "str":
            resolved[var_name] = _req_str(val, f"{scenario.scenario_id}.{var_name}")
        elif vtype == "supplier_scope":
            s_val = _req_str(val, f"{scenario.scenario_id}.{var_name}")
            if s_val not in {m.value for m in SupplierScope}:
                raise ChallengeValidationError(
                    f"{scenario.scenario_id}.{var_name}: invalid supplier_scope {s_val!r}"
                )
            resolved[var_name] = s_val
        elif vtype == "bool":
            if not isinstance(val, bool):
                raise ChallengeValidationError(
                    f"{scenario.scenario_id}.{var_name}: expected strict bool, got {type(val).__name__}"
                )
            resolved[var_name] = val
        elif vtype == "str_list":
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                raise ChallengeValidationError(
                    f"{scenario.scenario_id}.{var_name}: expected list of non-empty strings"
                )
            resolved[var_name] = list(val)
        else:
            raise ChallengeValidationError(
                f"{scenario.scenario_id}.{var_name}: unsupported variable type {vtype!r}"
            )
    return resolved


def validate_evidence_schema_spec(spec: Any, sid: str) -> dict[str, Any]:
    if not isinstance(spec, Mapping):
        raise ChallengeValidationError(f"{sid}.evidence_schema must be an object")
    req_fields = spec.get("required_fields")
    if not isinstance(req_fields, Mapping) or not req_fields:
        raise ChallengeValidationError(f"{sid}.evidence_schema.required_fields must be a non-empty object")
    for fname, frule in req_fields.items():
        if not isinstance(fname, str) or not fname.strip():
            raise ChallengeValidationError(f"{sid}.evidence_schema field name invalid")
        if not isinstance(frule, Mapping):
            raise ChallengeValidationError(f"{sid}.evidence_schema.{fname} rule must be an object")
        ftype = frule.get("type")
        if ftype not in ALLOWED_EVIDENCE_TYPES:
            raise ChallengeValidationError(
                f"{sid}.evidence_schema.{fname}.type invalid: {ftype!r}"
            )
    return dict(spec)


def validate_scenarios_data(
    raw_items: Sequence[Mapping[str, Any]],
    *,
    require_full_gate_coverage: bool = True,
    known_voice_fixture_ids: set[str] | None = None,
) -> list[ChallengeScenario]:
    """Validate challenge scenarios, duplicates, parameter schemas, and gate coverage."""
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
        raise ChallengeValidationError("Scenarios root must be a JSON array")

    voice_ids = known_voice_fixture_ids
    if voice_ids is None:
        voice_ids = {f.fixture_id for f in load_and_validate_corpus()}

    seen_ids: set[str] = set()
    covered_gates: set[str] = set()
    scenarios: list[ChallengeScenario] = []

    for idx, item in enumerate(raw_items):
        if not isinstance(item, Mapping):
            raise ChallengeValidationError(f"Scenario[{idx}] must be an object")

        sid = _req_str(item.get("scenario_id"), f"scenario[{idx}].scenario_id")
        if sid in seen_ids:
            raise ChallengeValidationError(f"Duplicate scenario_id: {sid!r}")
        seen_ids.add(sid)

        title = _req_str(item.get("title"), f"{sid}.title")
        category = _req_str(item.get("category"), f"{sid}.category")
        role = _req_str(item.get("product_role"), f"{sid}.product_role")
        if role not in ALLOWED_ROLES:
            raise ChallengeValidationError(f"{sid}.product_role invalid: {role!r}")

        gates = _req_str_list(item.get("gates"), f"{sid}.gates")
        for g in gates:
            if g not in ALL_GATES:
                raise ChallengeValidationError(f"{sid}.gates contains unknown gate {g!r}")
            covered_gates.add(g)

        clauses = _req_str_list(item.get("clauses"), f"{sid}.clauses")
        starting_state = _req_str(item.get("starting_state"), f"{sid}.starting_state")
        prereqs = _req_str_list(
            item.get("setup_prerequisites"), f"{sid}.setup_prerequisites"
        )

        mvars = item.get("mentor_variables")
        if not isinstance(mvars, dict):
            raise ChallengeValidationError(f"{sid}.mentor_variables must be an object")

        oracle_tmpl = item.get("oracle_template")
        if oracle_tmpl is not None and not isinstance(oracle_tmpl, dict):
            raise ChallengeValidationError(f"{sid}.oracle_template must be null or object")

        vrefs = _req_str_list(
            item.get("voice_fixture_refs", []), f"{sid}.voice_fixture_refs", allow_empty=True
        )
        for vref in vrefs:
            if vref not in voice_ids:
                raise ChallengeValidationError(
                    f"{sid}.voice_fixture_refs references unknown Module 2 fixture {vref!r}"
                )

        steps = _req_str_list(item.get("execution_steps"), f"{sid}.execution_steps")
        expected_res = _req_str(
            item.get("expected_observable_result"), f"{sid}.expected_observable_result"
        )
        expected_inv = _req_str(item.get("expected_invariant"), f"{sid}.expected_invariant")
        forbidden = _req_str(item.get("forbidden_outcome"), f"{sid}.forbidden_outcome")
        dep = _req_str(item.get("application_dependency"), f"{sid}.application_dependency")
        ev_req = _req_str_list(item.get("evidence_required"), f"{sid}.evidence_required")
        ev_schema = validate_evidence_schema_spec(item.get("evidence_schema"), sid)
        exec_status = _req_str(item.get("execution_status"), f"{sid}.execution_status")
        if exec_status not in ALLOWED_EXEC_STATUSES:
            raise ChallengeValidationError(f"{sid}.execution_status invalid: {exec_status!r}")

        scen = ChallengeScenario(
            scenario_id=sid,
            title=title,
            category=category,
            product_role=role,
            gates=gates,
            clauses=clauses,
            starting_state=starting_state,
            setup_prerequisites=prereqs,
            mentor_variables=mvars,
            oracle_template=oracle_tmpl,
            voice_fixture_refs=vrefs,
            execution_steps=steps,
            expected_observable_result=expected_res,
            expected_invariant=expected_inv,
            forbidden_outcome=forbidden,
            application_dependency=dep,
            evidence_required=ev_req,
            evidence_schema=ev_schema,
            execution_status=exec_status,
        )
        validate_mentor_parameters(scen, None)
        scenarios.append(scen)

    if require_full_gate_coverage:
        missing = sorted(set(ALL_GATES) - covered_gates)
        if missing:
            raise ChallengeValidationError(
                f"Challenge suite missing gate coverage for: {missing}"
            )

    return scenarios


def load_and_validate_scenarios(path: Path | None = None) -> list[ChallengeScenario]:
    """Load scenarios JSON and validate all schemas, defaults, and gate coverage."""
    target = path or (Path(__file__).resolve().parent / "scenarios.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return validate_scenarios_data(raw)
