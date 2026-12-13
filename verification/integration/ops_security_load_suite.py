"""Operations, Compose/Dockerfile security contract audit, backup/restore, and bounded local load (G09/G11)."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Sequence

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


def _strip_comments(text: str) -> list[str]:
    """Strip full-line and inline # comments without stripping non-comment tokens."""
    out: list[str] = []
    for raw in text.splitlines():
        cleaned = raw.split("#", 1)[0].strip()
        if cleaned:
            out.append(cleaned)
    return out


def _dockerignore_effectively_ignores(lines: list[str], pattern: str) -> bool:
    """Return True iff pattern (or broader prefix) is actively ignored without later ! negation."""
    low_lines = [ln.casefold() for ln in lines]
    pat_cf = pattern.casefold()
    negated = any(ln.startswith("!") and (pat_cf in ln or ln == f"!{pat_cf}") for ln in low_lines)
    if negated:
        return False
    return any(ln == pat_cf or (pat_cf == ".env" and ln in (".env", ".env*", ".env.*", "**/.env")) for ln in low_lines)


def audit_deployment_and_docker_contracts(repo_root: Path) -> dict[str, Any]:
    """Read-only static contract check ignoring comments, rejecting USER root and negated ignores."""
    import re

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

    di_lines = _strip_comments(dockerignore.read_text(encoding="utf-8", errors="replace"))
    required_ignores = (".env", "deployment.env", "*.pem", "*.key")
    missing_ignores = [pat for pat in required_ignores if not _dockerignore_effectively_ignores(di_lines, pat)]

    compose_active = "\n".join(_strip_comments(compose.read_text(encoding="utf-8", errors="replace"))).casefold()
    has_pg16 = "postgres:16" in compose_active
    has_migrate_owner = bool(re.search(r"\b(migrate|alembic)\b", compose_active))

    env_lines = _strip_comments(env_example.read_text(encoding="utf-8", errors="replace"))
    unsafe_defaults = []
    for ln in env_lines:
        if ln == "DEMO_ACCOUNTS_ENABLED=true":
            unsafe_defaults.append("DEMO_ACCOUNTS_ENABLED=true in .env.example")
        if ln == "ADMIN_PASSWORD=admin123":
            unsafe_defaults.append("ADMIN_PASSWORD=admin123 hardcoded in .env.example")

    df_lines = _strip_comments(dockerfile.read_text(encoding="utf-8", errors="replace"))
    effective_users: list[str] = []
    for ln in df_lines:
        m = re.match(r"^USER\s+([^\s]+)", ln, flags=re.IGNORECASE)
        if m:
            effective_users.append(m.group(1).strip())
    last_user = effective_users[-1] if effective_users else None
    has_non_root = bool(last_user) and last_user.split(":")[0].casefold() not in ("root", "0")

    issues = []
    if missing_ignores:
        issues.append(f".dockerignore missing effective exclusions (or negated by '!'): {missing_ignores}")
    if not has_pg16:
        issues.append("docker-compose.yml does not actively specify postgres:16")
    if not has_migrate_owner:
        issues.append("docker-compose.yml lacks active migration step/service (C14 single migration owner)")
    if unsafe_defaults:
        issues.extend(unsafe_defaults)
    if not has_non_root:
        issues.append(f"Dockerfile missing non-root final USER instruction (effective USER={last_user!r})")

    return {
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "has_pg16": has_pg16,
        "has_migrate_owner": has_migrate_owner,
        "effective_docker_user": last_user,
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


PROHIBITED_RUNTIME_PACKAGES = (
    "boto3",
    "botocore",
    "aws_bedrock",
    "bedrock",
    "wispr",
    "langsmith",
    "langfuse",
    "arize-phoenix",
    "phoenix-otel",
)


def assert_p01_google_only_dependencies(
    active_dependencies: Sequence[str],
    active_env_keys: Sequence[str],
    active_adapter_names: Sequence[str],
) -> None:
    """P01/D02: Enforce Google Cloud-only active dependencies, config keys, and adapters."""
    joined_deps = [str(d).strip().casefold() for d in active_dependencies]
    joined_env = [str(k).strip().casefold() for k in active_env_keys]
    joined_adp = [str(a).strip().casefold() for a in active_adapter_names]

    for bad in PROHIBITED_RUNTIME_PACKAGES:
        for dep in joined_deps:
            _req(bad not in dep, f"P01 prohibited active dependency {dep!r} matched {bad!r}")
        for envk in joined_env:
            _req(bad not in envk, f"P01 prohibited active env config {envk!r} matched {bad!r}")
        for adp in joined_adp:
            _req(bad not in adp, f"P01 prohibited active adapter {adp!r} matched {bad!r}")
    for forbidden_env in ("aws_access_key_id", "aws_secret_access_key", "wispr_api_key", "langchain_api_key"):
        _req(forbidden_env not in joined_env, f"P01 prohibited active env key {forbidden_env!r}")


def assert_p03_core_resilience_under_ai_and_network_outage(
    *,
    ai_outage_ready_status: int,
    ai_outage_manual_commerce_statuses: Sequence[int],
    ai_outage_market_cache_labeled_historical_or_unavailable: bool,
    ai_outage_fabricated_ai_or_price_emitted: bool,
    db_outage_ready_status: int,
    db_outage_write_status: int,
) -> None:
    """P03/D02/C10: Structured commerce works cleanly during Google/network outage while DB failure fails closed."""
    _req(ai_outage_ready_status == 200, f"P03 /health/ready must stay 200 during AI/network outage, got {ai_outage_ready_status}")
    _req(len(ai_outage_manual_commerce_statuses) >= 1, "P03 requires manual commerce workflow statuses during AI outage")
    for st in ai_outage_manual_commerce_statuses:
        _req(st in (200, 201), f"P03 manual workflow failed during AI outage: HTTP {st}")
    _req(
        ai_outage_market_cache_labeled_historical_or_unavailable,
        "P03 network/market upstream loss must label cache HISTORICAL/RECENT_CACHED or UNAVAILABLE",
    )
    _req(not ai_outage_fabricated_ai_or_price_emitted, "P03 outage emitted fabricated AI/price response")
    _req(db_outage_ready_status == 503, f"P03 DB outage /health/ready must be 503, got {db_outage_ready_status}")
    _req(db_outage_write_status in (500, 503), f"P03 DB outage write must fail closed 500/503, got {db_outage_write_status}")


def assert_local_same_origin_demo_deployment(
    *,
    selected_target: str,
    pg_major_version: int,
    sqlite_used: bool,
    single_origin_fastapi_serves_vite: bool,
    two_independent_profiles_verified: bool,
    docker_mandatory_for_local_demo: bool = False,
    claims_local_is_offline_ai: bool = False,
    cloud_deployment_status: str = "NOT_RUN",
) -> None:
    """T17/D02/08: Validate primary local PG16 same-origin laptop deployment separately from optional cloud."""
    _req(
        selected_target == "LOCAL_PG16_SAME_ORIGIN",
        f"T17 local demo audit expected LOCAL_PG16_SAME_ORIGIN, got {selected_target!r}",
    )
    _req(not sqlite_used and pg_major_version >= 16, "T17 local demo requires real PostgreSQL >=16, never SQLite")
    _req(single_origin_fastapi_serves_vite, "T17 local demo requires single-origin FastAPI serving built Vite assets")
    _req(two_independent_profiles_verified, "T17 local demo requires two independent browser profiles")
    _req(not docker_mandatory_for_local_demo, "T17 local native PG16 demo does not mandate Docker Compose")
    _req(not claims_local_is_offline_ai, "T17 local demo must never claim local deployment means offline AI")
    _req(cloud_deployment_status == "NOT_RUN", "T17 local demo must keep undeployed Cloud Run/SQL as NOT_RUN")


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
    expected_ids = ("OBL_OPS_01", "OBL_OPS_02", "OBL_OPS_03", "P01", "P03")
    recorder = SuiteRunRecorder(
        suite_name="c1_ops_security_load",
        scope="C1_OPS_SECURITY_LOAD",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=expected_ids,
    )
    from . import live_ops
    from .c1_commercial_driver import C1CommercialDriver
    from .live_commerce import Trade
    from .pg_harness import Postgres16Harness

    driver = C1CommercialDriver(config, Postgres16Harness(config))
    try:
        identity = driver.verify_prerequisites()["c1_identity"]
        recorder.application_service = identity.get("service") or identity["app"]
        live_ops.checkout(repo_root, config.expected_revision)
    except BlockedExternalDependency as exc:
        for cid in expected_ids:
            recorder.record_case(cid, "NOT_RUN", error=exc.dependency)
        return recorder.summarize()

    def record(cid, run, key, expected):
        try:
            detail = run()
            observed = detail[key]
            _req(observed == expected, "Operational observation mismatch")
            recorder.record_case(
                cid,
                "PASS",
                observed_assertions=[
                    {
                        "assertion_id": key,
                        "expected": expected,
                        "observed": observed,
                        "passed": True,
                    }
                ],
                detail=detail,
            )
            return detail
        except BlockedExternalDependency as exc:
            recorder.record_case(cid, "NOT_RUN", error=exc.dependency)
        except Exception as exc:
            recorder.record_case(cid, "FAIL", error=type(exc).__name__)
        return None

    record("OBL_OPS_01", lambda: live_ops.compose(repo_root, config), "compose_exit", 0)
    record("P01", lambda: live_ops.runtime_scan(repo_root), "google_only", True)
    try:
        trade = Trade(driver)
    except (BlockedExternalDependency, AssertionError) as exc:
        for cid in ("OBL_OPS_02", "OBL_OPS_03", "P03"):
            recorder.record_case(
                cid,
                "NOT_RUN" if isinstance(exc, BlockedExternalDependency) else "FAIL",
                error=type(exc).__name__,
            )
        return recorder.summarize()
    record("OBL_OPS_03", lambda: live_ops.load(trade), "error_count", 0)
    statuses = record("P03", lambda: live_ops.outage(trade), "db_write", 503)
    if statuses is None:
        recorder.record_case(
            "OBL_OPS_02", "NOT_RUN", error="Missing observed readiness under DB outage"
        )
    else:
        record(
            "OBL_OPS_02", lambda: live_ops.restore(trade, statuses), "upgrade_exit", 0
        )
    return recorder.summarize()
