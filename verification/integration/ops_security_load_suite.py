"""Operations, Compose/Dockerfile security contract audit, backup/restore, and bounded local load (G09/G11)."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Mapping

from verification.integration.config import BlockedExternalDependency, HarnessConfigError, TargetConfig
from verification.integration.evidence import SuiteRunRecorder
from verification.reporting.aggregator import compute_nearest_rank_percentile

MAX_SAFE_CONCURRENCY = 16
MAX_SAFE_REQUESTS = 200


class OpsContractViolation(AssertionError):
    """Raised when Compose/security config, DB readiness/restore, or bounded load invariant fails."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise OpsContractViolation(msg)


def audit_deployment_and_docker_contracts(repo_root: Path) -> dict[str, Any]:
    """Read-only static contract check for C1 .dockerignore, docker-compose.yml, Dockerfile, and .env.example."""
    dockerignore = repo_root / ".dockerignore"
    compose = repo_root / "docker-compose.yml"
    dockerfile = repo_root / "Dockerfile"
    env_example = repo_root / ".env.example"

    missing_files = [
        p.name for p in (dockerignore, compose, dockerfile, env_example) if not p.exists()
    ]
    if missing_files:
        return {
            "status": "BLOCKED",
            "reason": f"Missing infra/deploy files for read-only audit: {missing_files}",
            "missing_files": missing_files,
        }

    di_text = dockerignore.read_text(encoding="utf-8", errors="replace").casefold()
    required_ignores = (".env", "deployment.env", "*.pem", "*.key")
    missing_ignores = [pat for pat in required_ignores if pat not in di_text]

    compose_text = compose.read_text(encoding="utf-8", errors="replace").casefold()
    has_pg16 = "postgres:16" in compose_text
    has_migrate_owner = "migrate" in compose_text or "alembic" in compose_text

    env_text = env_example.read_text(encoding="utf-8", errors="replace")
    unsafe_defaults = []
    if "DEMO_ACCOUNTS_ENABLED=true" in env_text:
        unsafe_defaults.append("DEMO_ACCOUNTS_ENABLED=true in .env.example")
    if "ADMIN_PASSWORD=admin123" in env_text:
        unsafe_defaults.append("ADMIN_PASSWORD=admin123 hardcoded in .env.example")

    df_text = dockerfile.read_text(encoding="utf-8", errors="replace").casefold()
    has_non_root = "user " in df_text

    issues = []
    if missing_ignores:
        issues.append(f".dockerignore missing credential exclusions: {missing_ignores}")
    if not has_pg16:
        issues.append("docker-compose.yml does not specify postgres:16")
    if not has_migrate_owner:
        issues.append("docker-compose.yml lacks dedicated migration step/service (C14 single migration owner)")
    if unsafe_defaults:
        issues.extend(unsafe_defaults)
    if not has_non_root:
        issues.append("Dockerfile missing non-root USER instruction")

    return {
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "has_pg16": has_pg16,
        "has_migrate_owner": has_migrate_owner,
        "has_non_root_docker_user": has_non_root,
    }


def assert_backup_restore_and_readiness(
    *,
    agreements_before: int,
    agreements_after_restore: int,
    ledger_sum_before_paise: int,
    ledger_sum_after_restore_paise: int,
    repeat_upgrade_head_exit_code: int,
    ready_status_when_db_down: int,
    ready_status_when_optional_ai_down: int,
) -> None:
    _req(agreements_after_restore == agreements_before, "OPS-02 backup/restore altered agreement count")
    _req(ledger_sum_after_restore_paise == ledger_sum_before_paise, "OPS-02 backup/restore altered ledger total")
    _req(repeat_upgrade_head_exit_code == 0, "OPS-02 repeat alembic upgrade head failed idempotency")
    _req(ready_status_when_db_down == 503, f"OPS-02 core DB unavailable must return /health/ready 503, got {ready_status_when_db_down}")
    _req(ready_status_when_optional_ai_down == 200, "OPS-02 optional provider failure broke core /health/ready")


def run_bounded_local_load(
    worker_fn: Callable[[int], tuple[bool, str | None]],
    *,
    concurrency: int = 4,
    total_requests: int = 20,
    environment_label: str = "disposable_local",
) -> dict[str, Any]:
    """Execute bounded local workflow concurrency and measure actual latencies without p95 inference."""
    if concurrency < 1 or concurrency > MAX_SAFE_CONCURRENCY:
        raise HarnessConfigError(f"concurrency={concurrency} exceeds bounded local cap [1, {MAX_SAFE_CONCURRENCY}]")
    if total_requests < 1 or total_requests > MAX_SAFE_REQUESTS:
        raise HarnessConfigError(f"total_requests={total_requests} exceeds bounded cap [1, {MAX_SAFE_REQUESTS}]")

    latencies_ms: list[float] = []
    error_categories: dict[str, int] = {}
    ok_count = 0
    err_count = 0
    lock = threading.Lock()
    t_start = time.monotonic()

    def _run_one(idx: int) -> None:
        nonlocal ok_count, err_count
        t0 = time.monotonic()
        try:
            ok, err_cat = worker_fn(idx)
        except Exception as exc:
            ok, err_cat = False, type(exc).__name__
        dt_ms = round((time.monotonic() - t0) * 1000.0, 3)
        with lock:
            latencies_ms.append(dt_ms)
            if ok:
                ok_count += 1
            else:
                err_count += 1
                key = str(err_cat or "UNKNOWN_ERROR")
                error_categories[key] = error_categories.get(key, 0) + 1

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futs = [pool.submit(_run_one, i) for i in range(total_requests)]
        for f in as_completed(futs):
            f.result()

    elapsed_s = max(time.monotonic() - t_start, 0.0001)
    return {
        "environment": environment_label,
        "scope_disclaimer": "Bounded local workflow sample only; does NOT establish production HA or cloud scaling.",
        "concurrency": concurrency,
        "sample_count": len(latencies_ms),
        "success_count": ok_count,
        "error_count": err_count,
        "error_categories": error_categories,
        "throughput_rps": round(len(latencies_ms) / elapsed_s, 2),
        "latency_ms": {
            "median_ms": compute_nearest_rank_percentile(latencies_ms, 50),
            "p95_ms": compute_nearest_rank_percentile(latencies_ms, 95),
            "max_ms": round(max(latencies_ms), 3),
            "p95_inferred_from_median": False,
        },
    }


def run_ops_security_load_suite(config: TargetConfig, *, repo_root: Path | None = None) -> tuple[dict[str, Any], int]:
    recorder = SuiteRunRecorder(
        suite_name="c1_ops_security_load",
        scope="C1_OPS_SECURITY_LOAD",
        run_id=config.run_id,
        target_revision=config.expected_revision,
    )
    if repo_root is not None:
        audit = audit_deployment_and_docker_contracts(repo_root)
        if audit["status"] == "PASS":
            recorder.record_case("OBL_OPS_01", "PASS", detail=audit)
        elif audit["status"] == "BLOCKED":
            recorder.record_case("OBL_OPS_01", "NOT_RUN", error=audit["reason"])
        else:
            recorder.record_case("OBL_OPS_01", "FAIL", detail=audit, error="; ".join(audit["issues"]))
    else:
        recorder.record_case("OBL_OPS_01", "NOT_RUN", error="No C1 candidate checkout supplied for Compose/Docker audit.")

    try:
        config.require_mutation_allowed()
        recorder.record_case("OBL_OPS_02", "NOT_RUN", error="Awaiting disposable PG16 + C1 Alembic restore target.")
        recorder.record_case("OBL_OPS_03", "NOT_RUN", error="Awaiting running disposable C1 API target for bounded local load.")
    except BlockedExternalDependency as exc:
        for cid in ("OBL_OPS_02", "OBL_OPS_03"):
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")

    return recorder.summarize()
