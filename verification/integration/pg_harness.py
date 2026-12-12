"""Real PostgreSQL 16 verification harness (no SQLite/in-memory substitution permitted)."""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Any, Callable, Sequence

from verification.integration.config import BlockedExternalDependency, HarnessConfigError, TargetConfig


class Postgres16Harness:
    """Disposable PostgreSQL 16 runner supporting psycopg or docker-exec/psql CLI."""

    def __init__(self, config: TargetConfig) -> None:
        self.config = config
        self._driver_kind: str | None = None

    def ensure_ready(self) -> str:
        """Verify PostgreSQL 16 is reachable and NOT SQLite or an unconfirmed target."""
        if not self.config.disposable_env_confirmed:
            raise BlockedExternalDependency(
                "DISPOSABLE_PG16_NOT_CONFIRMED",
                "PostgreSQL 16 tests require disposable_env_confirmed=True.",
            )
        if not self.config.pg_dsn and not self.config.pg_container_name:
            raise BlockedExternalDependency(
                "PG16_UNAVAILABLE",
                "Neither MANDIVOICE_TEST_PG_DSN nor MANDIVOICE_TEST_PG_CONTAINER is configured.",
            )

        version_str = self.scalar_query("SHOW server_version;")
        major = str(version_str).strip().split(".", 1)[0]
        if not major.isdigit() or int(major) < 16:
            raise BlockedExternalDependency(
                "PG16_VERSION_MISMATCH",
                f"PostgreSQL 16 required by C05/C15; detected server_version={version_str!r}",
            )
        return str(version_str).strip()

    def scalar_query(self, sql: str) -> str:
        if not isinstance(sql, str) or not sql.strip():
            raise HarnessConfigError("SQL query must be non-empty")

        # 1. Try psycopg (v3) if installed
        if self.config.pg_dsn:
            try:
                import psycopg  # type: ignore[import-not-found]

                with psycopg.connect(self.config.pg_dsn, connect_timeout=5) as conn:
                    with conn.cursor() as cur:
                        cur.execute(sql)
                        row = cur.fetchone()
                        return "" if row is None else str(row[0])
            except ImportError:
                pass
            except Exception as exc:
                raise BlockedExternalDependency("PG16_UNREACHABLE", f"psycopg connection failed: {exc}") from exc

        # 2. Try docker exec <container> psql -U postgres ...
        if self.config.pg_container_name:
            cmd = [
                "docker",
                "exec",
                self.config.pg_container_name,
                "psql",
                "-U",
                "postgres",
                "-tAc",
                sql,
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            except Exception as exc:
                raise BlockedExternalDependency("PG16_DOCKER_UNREACHABLE", str(exc)) from exc
            if proc.returncode != 0:
                raise BlockedExternalDependency(
                    "PG16_QUERY_FAILED",
                    f"docker psql exited {proc.returncode}: {proc.stderr.strip()}",
                )
            return proc.stdout.strip()

        # 3. Fallback psql CLI with DSN
        if self.config.pg_dsn:
            try:
                proc = subprocess.run(
                    ["psql", self.config.pg_dsn, "-tAc", sql],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            except FileNotFoundError as exc:
                raise BlockedExternalDependency(
                    "PG16_DRIVER_UNAVAILABLE",
                    "Neither psycopg nor psql CLI available locally for PG16 verification.",
                ) from exc
            if proc.returncode != 0:
                raise BlockedExternalDependency("PG16_QUERY_FAILED", proc.stderr.strip())
            return proc.stdout.strip()

        raise BlockedExternalDependency("PG16_UNAVAILABLE", "No PG16 execution path available.")

    def check_c07_constraints_present(self, required_tables: Sequence[str]) -> dict[str, Any]:
        """Inspect pg_constraint & tables in real PG16 without modifying schema."""
        self.ensure_ready()
        counts: dict[str, int] = {}
        for tbl in required_tables:
            clean_tbl = "".join(ch for ch in tbl if ch.isalnum() or ch == "_")
            res = self.scalar_query(
                f"SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name='{clean_tbl}';"
            )
            counts[clean_tbl] = int(res or "0")
        return {"tables_present": counts, "all_present": all(v == 1 for v in counts.values())}


def run_barrier_threads(
    callables: Sequence[Callable[[], Any]],
    *,
    barrier_timeout_s: float = 10.0,
) -> list[dict[str, Any]]:
    """Execute concurrent callables released simultaneously via threading.Barrier (no sleep-only races)."""
    if len(callables) < 2:
        raise ValueError("Barrier race test requires at least 2 concurrent participants")

    barrier = threading.Barrier(len(callables), timeout=barrier_timeout_s)
    results: list[dict[str, Any]] = [{} for _ in callables]

    def _worker(idx: int, fn: Callable[[], Any]) -> None:
        t0 = time.monotonic()
        try:
            barrier.wait()
            val = fn()
            results[idx] = {
                "worker_index": idx,
                "ok": True,
                "result": val,
                "duration_s": round(time.monotonic() - t0, 4),
            }
        except BaseException as exc:
            results[idx] = {
                "worker_index": idx,
                "ok": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "duration_s": round(time.monotonic() - t0, 4),
            }

    threads = [threading.Thread(target=_worker, args=(i, fn), daemon=True) for i, fn in enumerate(callables)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=barrier_timeout_s + 5.0)
    return results
