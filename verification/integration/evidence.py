"""Sanitized per-suite evidence tracking & canary redaction contract (no secrets/PII persisted)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_BLOCKED = 2

VERIFICATION_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RUNS_DIR = VERIFICATION_DIR / "evidence" / "runs"

SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "secret",
        "api_key",
        "token",
        "token_hash",
        "csrf_hash",
        "csrf_token",
        "authorization",
        "cookie",
        "set-cookie",
        "x-csrf-token",
        "dsn",
        "pg_dsn",
        "database_url",
        "private_key",
        "raw_transcript",
        "raw_audio",
        "budget_paise",
        "private_budget",
    }
)
_INLINE_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._-]+|AIza[0-9A-Za-z_-]{20,}|postgresql://[^\s\"']+|-----BEGIN [A-Z ]*PRIVATE KEY-----)",
    re.IGNORECASE,
)
_GENERIC_PROSE_ONLY = frozenset({"ok", "pass", "passed", "success", "succeeded", "done", "valid", "true", "verified", "succeeded."})


def _sha256_prefix(val: str, length: int = 12) -> str:
    return hashlib.sha256(val.encode("utf-8")).hexdigest()[:length]


def _is_generic_prose(val: Any) -> bool:
    return isinstance(val, str) and (not val.strip() or val.strip().casefold() in _GENERIC_PROSE_ONLY)


def validate_observed_assertion(
    obs: Mapping[str, Any],
    *,
    case_id: str,
    require_pass: bool = False,
    canary_values: Sequence[str] = (),
) -> dict[str, Any]:
    """Validate structured observed assertion evidence (reject generic descriptions & contradictions)."""
    if not isinstance(obs, Mapping):
        raise ValueError(f"{case_id}: observed_assertion entry must be a mapping")
    aid = obs.get("assertion_id")
    if not isinstance(aid, str) or not aid.strip():
        raise ValueError(f"{case_id}: observed_assertion requires non-empty assertion_id")
    if "expected" not in obs or obs["expected"] is None or _is_generic_prose(obs["expected"]):
        raise ValueError(f"{case_id}.{aid}: observed_assertion requires concrete 'expected' invariant/value")
    if "observed" not in obs or obs["observed"] is None or _is_generic_prose(obs["observed"]):
        raise ValueError(f"{case_id}.{aid}: observed_assertion requires concrete 'observed' measurement")
    passed = obs.get("passed")
    if not isinstance(passed, bool):
        raise ValueError(f"{case_id}.{aid}: observed_assertion requires boolean 'passed'")
    if require_pass and passed is not True:
        raise ValueError(f"{case_id}.{aid}: PASS case cannot contain failed/unverified observed_assertion")

    exp_val = obs["expected"]
    obs_val = obs["observed"]
    if passed is True:
        if type(exp_val) is type(obs_val) and isinstance(exp_val, (bool, int)) and exp_val != obs_val:
            raise ValueError(
                f"{case_id}.{aid}: contradictory observation (passed=True with expected={exp_val!r} != observed={obs_val!r})"
            )
        if isinstance(exp_val, Mapping) and isinstance(obs_val, Mapping):
            for k in set(exp_val.keys()) & set(obs_val.keys()):
                ev, ov = exp_val[k], obs_val[k]
                if type(ev) is type(ov) and isinstance(ev, (bool, int, str)) and ev != ov:
                    raise ValueError(
                        f"{case_id}.{aid}: contradictory key {k!r} (expected={ev!r} != observed={ov!r})"
                    )

    sanitized = sanitize_evidence_payload(dict(obs), canary_values=canary_values)
    sanitized["assertion_id"] = aid.strip()
    return sanitized


def sanitize_evidence_payload(obj: Any, *, canary_values: Sequence[str] = ()) -> Any:
    """Recursively redact sensitive keys, inline tokens, DSNs, and private budget canaries."""
    if isinstance(obj, Mapping):
        clean: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).strip().casefold()
            if kl in SENSITIVE_KEYS or "password" in kl or "secret" in kl:
                clean[str(k)] = "[REDACTED]"
            else:
                clean[str(k)] = sanitize_evidence_payload(v, canary_values=canary_values)
        return clean
    if isinstance(obj, list):
        return [sanitize_evidence_payload(item, canary_values=canary_values) for item in obj]
    if isinstance(obj, tuple):
        return [sanitize_evidence_payload(item, canary_values=canary_values) for item in obj]
    if isinstance(obj, str):
        out = _INLINE_SECRET_RE.sub("[REDACTED_INLINE]", obj)
        for canary in canary_values:
            if canary and canary in out:
                out = out.replace(canary, f"[CANARY_REDACTED:{_sha256_prefix(canary, 8)}]")
        return out
    return obj


def check_canary_absent(payloads: Sequence[Any], canary_value: str) -> dict[str, Any]:
    """Verify a private budget/text canary literal is absent across inspected payloads without printing it."""
    if not isinstance(canary_value, str) or not canary_value.strip():
        raise ValueError("canary_value must be a non-empty string")
    digest = _sha256_prefix(canary_value, 16)
    leaked_indices: list[int] = []
    for idx, p in enumerate(payloads):
        serialized = p if isinstance(p, str) else json.dumps(p, ensure_ascii=False, sort_keys=True)
        if canary_value in serialized:
            leaked_indices.append(idx)
    return {
        "canary_absent": len(leaked_indices) == 0,
        "channels_checked": len(payloads),
        "leaked_channel_indices": leaked_indices,
        "canary_sha256_prefix": digest,
    }


def _git_state(repo_root: Path) -> dict[str, Any]:
    rev = "UNKNOWN"
    dirty = None
    try:
        p1 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo_root), capture_output=True, text=True, timeout=5)
        if p1.returncode == 0 and p1.stdout.strip():
            rev = p1.stdout.strip()
        p2 = subprocess.run(["git", "status", "--porcelain"], cwd=str(repo_root), capture_output=True, text=True, timeout=5)
        if p2.returncode == 0:
            dirty = bool(p2.stdout.strip())
    except Exception:
        pass
    return {"revision": rev, "dirty": dirty}


def _compute_source_digest(files: Sequence[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(files):
        if p.is_file():
            h.update(p.name.encode("utf-8"))
            h.update(hashlib.sha256(p.read_bytes()).hexdigest().encode("ascii"))
    return h.hexdigest()[:16]


@dataclass
class SuiteRunRecorder:
    """Records bounded, redacted acceptance run evidence with separate toolkit & app revisions."""

    suite_name: str
    scope: str
    run_id: str
    target_revision: str | None = None
    application_service: str | None = None
    expected_case_ids: tuple[str, ...] = ()
    runs_dir: Path = DEFAULT_RUNS_DIR
    canary_values: tuple[str, ...] = ()
    allow_dirty_workspace: bool = False
    _t0: float = field(default_factory=time.monotonic)
    _cases: list[dict[str, Any]] = field(default_factory=list)
    _seen_case_ids: set[str] = field(default_factory=set)

    def record_case(
        self,
        case_id: str,
        status: str,
        *,
        assertions: Sequence[str] = (),
        observed_assertions: Sequence[Mapping[str, Any]] = (),
        evidence_ref: str | None = None,
        before_state: Mapping[str, Any] | None = None,
        after_state: Mapping[str, Any] | None = None,
        http_outcomes: Sequence[Any] | None = None,
        db_invariants: Mapping[str, Any] | None = None,
        run_id: str | None = None,
        detail: Mapping[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("case_id must be a non-empty string")
        if run_id is not None and str(run_id).strip() != self.run_id:
            raise ValueError(f"{case_id}: run_id mismatch {run_id!r} != {self.run_id!r}")
        if case_id in self._seen_case_ids:
            raise ValueError(f"Duplicate case_id in integration evidence: {case_id!r}")
        if self.expected_case_ids and case_id not in self.expected_case_ids:
            raise ValueError(f"Unexpected case_id {case_id!r} not in expected_case_ids")
        if status not in ("PASS", "FAIL", "NOT_RUN", "BLOCKED"):
            raise ValueError(f"Invalid case status: {status!r}")
        clean_assertions = [str(a).strip() for a in assertions if isinstance(a, str) and a.strip()]
        clean_observed = [
            validate_observed_assertion(
                o,
                case_id=case_id,
                require_pass=(status == "PASS"),
                canary_values=self.canary_values,
            )
            for o in observed_assertions
        ]
        if status == "PASS" and not clean_observed:
            raise ValueError(
                f"{case_id}: PASS requires non-empty structured observed_assertions (assertion_id, expected, observed, passed=True); generic assertion descriptions alone are rejected"
            )
        if status == "PASS" and case_id.startswith("COMP-") and (before_state is None or after_state is None):
            raise ValueError(
                f"{case_id}: commercial transaction PASS requires before_state and after_state observations"
            )

        self._seen_case_ids.add(case_id)
        entry: dict[str, Any] = {
            "case_id": case_id,
            "run_id": self.run_id,
            "status": status,
            "assertions": clean_assertions,
            "observed_assertions": clean_observed,
        }
        if evidence_ref is not None:
            entry["evidence_ref"] = sanitize_evidence_payload(str(evidence_ref), canary_values=self.canary_values)
        if before_state is not None:
            entry["before_state"] = sanitize_evidence_payload(before_state, canary_values=self.canary_values)
        if after_state is not None:
            entry["after_state"] = sanitize_evidence_payload(after_state, canary_values=self.canary_values)
        if http_outcomes is not None:
            entry["http_outcomes"] = sanitize_evidence_payload(list(http_outcomes), canary_values=self.canary_values)
        if db_invariants is not None:
            entry["db_invariants"] = sanitize_evidence_payload(db_invariants, canary_values=self.canary_values)
        if detail is not None:
            entry["detail"] = sanitize_evidence_payload(detail, canary_values=self.canary_values)
        if error is not None:
            entry["error"] = sanitize_evidence_payload(error, canary_values=self.canary_values)
        self._cases.append(entry)

    def summarize(self) -> tuple[dict[str, Any], int]:
        duration_s = round(time.monotonic() - self._t0, 4)
        total = len(self._cases)
        passed = sum(1 for c in self._cases if c["status"] == "PASS")
        failed = sum(1 for c in self._cases if c["status"] == "FAIL")
        blocked = sum(1 for c in self._cases if c["status"] == "BLOCKED")
        not_run = sum(1 for c in self._cases if c["status"] == "NOT_RUN")
        missing_case_ids = [cid for cid in self.expected_case_ids if cid not in self._seen_case_ids]
        coverage_complete = len(missing_case_ids) == 0 and total > 0

        if failed > 0:
            overall = "FAIL"
            exit_code = EXIT_FAIL
        elif not coverage_complete or blocked > 0 or not_run > 0:
            if missing_case_ids and not_run == 0 and blocked == 0:
                overall = "INCOMPLETE"
            else:
                overall = "BLOCKED" if blocked > 0 else "NOT_RUN"
            exit_code = EXIT_BLOCKED
        else:
            overall = "PASS"
            exit_code = EXIT_PASS

        repo_state = _git_state(VERIFICATION_DIR.parent)
        src_digest = _compute_source_digest(sorted((VERIFICATION_DIR / "integration").glob("*.py")))
        payload = {
            "suite_name": self.suite_name,
            "scope": self.scope,
            "run_id": self.run_id,
            "verification_revision": repo_state["revision"],
            "verification_source_digest": src_digest,
            "verification_workspace_dirty": repo_state["dirty"],
            "application_revision": self.target_revision,
            "application_service": self.application_service,
            "tested_revision": self.target_revision or repo_state["revision"],
            "workspace_dirty": repo_state["dirty"],
            "dirty_workspace_disclosed": bool(repo_state["dirty"] and self.allow_dirty_workspace),
            "overall_status": overall,
            "exit_code": exit_code,
            "duration_s": duration_s,
            "expected_cases": len(self.expected_case_ids) if self.expected_case_ids else total,
            "coverage_complete": coverage_complete,
            "missing_case_ids": missing_case_ids,
            "counts": {
                "total": total,
                "passed": passed,
                "failed": failed,
                "blocked": blocked,
                "not_run": not_run,
            },
            "cases": self._cases,
        }
        return payload, exit_code

    def write_artifacts(self) -> tuple[Path, dict[str, Any], int]:
        summary, ec = self.summarize()
        run_dir = self.runs_dir / self.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        out_path = run_dir / f"{self.suite_name}.json"
        out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return out_path, summary, ec
