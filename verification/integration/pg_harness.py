"""Real PostgreSQL 16 verification harness (no SQLite/in-memory substitution permitted)."""

from __future__ import annotations

import json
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

                with psycopg.connect(self.config.pg_dsn.replace("postgresql+psycopg://","postgresql://",1), connect_timeout=5) as conn:
                    with conn.cursor() as cur:
                        cur.execute(sql)
                        row = cur.fetchone()
                        if row and isinstance(row[0], (dict, list)):
                            return json.dumps(row[0], allow_nan=False)
                        return "" if row is None else str(row[0])
            except ImportError:
                pass
            except Exception as exc:
                raise BlockedExternalDependency("PG16_UNREACHABLE", f"psycopg failed ({type(exc).__name__})") from exc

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

    def json_query(self, sql: str) -> Any:
        """Execute a scalar JSON query (typically coalesce(json_agg(...), '[]')) and parse JSON."""
        raw = self.scalar_query(sql)
        if not raw:
            return []
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise BlockedExternalDependency("PG16_INVALID_CATALOG_JSON", str(exc)) from exc

    def fetch_c05_catalog_snapshot(self) -> dict[str, Any]:
        """Fetch structured PostgreSQL 16 catalog metadata for semantic C05 verification."""
        self.ensure_ready()
        tables = self.json_query(
            "SELECT coalesce(json_agg(table_name ORDER BY table_name), '[]'::json) "
            "FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
        )
        col_rows = self.json_query(
            "SELECT coalesce(json_agg(json_build_object("
            "'table', table_name, 'column', column_name, 'data_type', data_type, 'udt_name', udt_name, 'nullable', (is_nullable = 'YES')"
            ") ORDER BY table_name, ordinal_position), '[]'::json) "
            "FROM information_schema.columns WHERE table_schema='public';"
        )
        check_rows = self.json_query(
            "SELECT coalesce(json_agg(json_build_object("
            "'table', r.relname, 'name', c.conname, 'definition', pg_get_constraintdef(c.oid, true)"
            ") ORDER BY r.relname, c.conname), '[]'::json) "
            "FROM pg_constraint c JOIN pg_class r ON c.conrelid = r.oid "
            "JOIN pg_namespace n ON n.oid = r.relnamespace "
            "WHERE n.nspname = 'public' AND c.contype = 'c' AND c.convalidated;"
        )
        # A domain CHECK belongs to pg_type, not to the table. Resolve the
        # actual column binding and validated predicate, never just the name.
        domain_checks = self.json_query(
            """SELECT coalesce(json_agg(json_build_object('table',r.relname,
                     'column',a.attname,'definition',pg_get_constraintdef(c.oid,true))), '[]'::json)
               FROM pg_attribute a JOIN pg_class r ON r.oid=a.attrelid
               JOIN pg_namespace n ON n.oid=r.relnamespace
               JOIN pg_constraint c ON c.contypid=a.atttypid
               WHERE n.nspname='public' AND c.contype='c' AND c.convalidated
                   AND a.attnum>0 AND NOT a.attisdropped AND a.attnotnull"""
        )
        uniq_rows = self.json_query(
            "SELECT coalesce(json_agg(json_build_object("
            "'table', tbl.relname, 'index_name', idx.relname, 'unique', ix.indisunique, 'primary', ix.indisprimary, "
            "'columns', (SELECT array_agg(att.attname ORDER BY ord.n) FROM unnest(ix.indkey) WITH ORDINALITY AS ord(attnum, n) "
            "JOIN pg_attribute att ON att.attrelid = tbl.oid AND att.attnum = ord.attnum WHERE ord.attnum > 0), "
            "'predicate', pg_get_expr(ix.indpred, ix.indrelid, true), "
            "'indexdef', pg_get_indexdef(idx.oid)"
            ") ORDER BY tbl.relname, idx.relname), '[]'::json) "
            "FROM pg_index ix "
            "JOIN pg_class tbl ON tbl.oid = ix.indrelid "
            "JOIN pg_class idx ON idx.oid = ix.indexrelid "
            "JOIN pg_namespace n ON n.oid = tbl.relnamespace "
            "WHERE n.nspname = 'public' AND ix.indisvalid;"
        )
        fk_rows = self.json_query(
            "SELECT coalesce(json_agg(json_build_object("
            "'table', tc.table_name, "
            "'columns', (SELECT array_agg(kcu.column_name ORDER BY kcu.ordinal_position) "
            "FROM information_schema.key_column_usage kcu WHERE kcu.constraint_schema = tc.constraint_schema AND kcu.constraint_name = tc.constraint_name), "
            "'ref_table', ccu.table_name, "
            "'delete_rule', rc.delete_rule"
            ") ORDER BY tc.table_name, tc.constraint_name), '[]'::json) "
            "FROM information_schema.table_constraints tc "
            "JOIN information_schema.referential_constraints rc ON rc.constraint_schema = tc.constraint_schema AND rc.constraint_name = tc.constraint_name "
            "JOIN (SELECT DISTINCT constraint_schema, constraint_name, table_name FROM information_schema.constraint_column_usage) ccu "
            "ON ccu.constraint_schema = rc.unique_constraint_schema AND ccu.constraint_name = rc.unique_constraint_name "
            "WHERE tc.constraint_schema = 'public' AND tc.constraint_type = 'FOREIGN KEY';"
        )
        alembic_revs: list[str] = []
        if isinstance(tables, list) and "alembic_version" in tables:
            raw_revs = self.json_query("SELECT coalesce(json_agg(version_num ORDER BY version_num), '[]'::json) FROM alembic_version;")
            if isinstance(raw_revs, list):
                alembic_revs = [str(x) for x in raw_revs]

        columns_by_table: dict[str, dict[str, dict[str, Any]]] = {}
        for r in col_rows if isinstance(col_rows, list) else ():
            t = str(r.get("table", ""))
            c = str(r.get("column", ""))
            if t and c:
                columns_by_table.setdefault(t, {})[c] = {
                    "data_type": str(r.get("data_type", "")).lower(),
                    "udt_name": str(r.get("udt_name", "")).lower(),
                    "nullable": bool(r.get("nullable", True)),
                }

        checks_by_table: dict[str, list[str]] = {}
        for r in check_rows if isinstance(check_rows, list) else ():
            t = str(r.get("table", ""))
            d = str(r.get("definition", ""))
            if t and d:
                checks_by_table.setdefault(t, []).append(d)

        indexes_by_table: dict[str, list[dict[str, Any]]] = {}
        for r in uniq_rows if isinstance(uniq_rows, list) else ():
            t = str(r.get("table", ""))
            if t:
                indexes_by_table.setdefault(t, []).append(dict(r))

        cascade_fks = [dict(r) for r in (fk_rows if isinstance(fk_rows, list) else ()) if str(r.get("delete_rule", "")).upper() == "CASCADE"]
        return {
            "tables": list(tables) if isinstance(tables, list) else [],
            "columns": columns_by_table,
            "checks": checks_by_table,
            "domain_checks": domain_checks,
            "indexes": indexes_by_table,
            "foreign_keys": list(fk_rows) if isinstance(fk_rows, list) else [],
            "cascade_fks": cascade_fks,
            "alembic_revisions": alembic_revs,
        }


MAX_BARRIER_WORKERS = 16
MAX_BARRIER_TIMEOUT_S = 30.0
MAX_WORKER_TIMEOUT_S = 60.0


class ConcurrencyExecutionError(RuntimeError):
    """Raised when barrier workers hang, time out, or exceed configured bounds."""


def assert_all_workers_finished(outcomes: Sequence[Mapping[str, Any]]) -> None:
    unfinished = [o for o in outcomes if not o or o.get("unfinished") is True]
    if unfinished:
        raise ConcurrencyExecutionError(
            f"Detected {len(unfinished)} unfinished concurrency worker(s): {unfinished}"
        )


def run_barrier_threads(
    callables: Sequence[Callable[[], Any]],
    *,
    barrier_timeout_s: float = 10.0,
    worker_timeout_s: float = 30.0,
    raise_on_unfinished: bool = False,
) -> list[dict[str, Any]]:
    """Execute bounded concurrent callables via threading.Barrier and detect unfinished workers."""
    if len(callables) < 2 or len(callables) > MAX_BARRIER_WORKERS:
        raise HarnessConfigError(
            f"Barrier worker count {len(callables)} outside allowed bounds [2, {MAX_BARRIER_WORKERS}]"
        )
    if barrier_timeout_s <= 0 or barrier_timeout_s > MAX_BARRIER_TIMEOUT_S:
        raise HarnessConfigError(f"barrier_timeout_s={barrier_timeout_s} outside (0, {MAX_BARRIER_TIMEOUT_S}]")
    if worker_timeout_s <= 0 or worker_timeout_s > MAX_WORKER_TIMEOUT_S:
        raise HarnessConfigError(f"worker_timeout_s={worker_timeout_s} outside (0, {MAX_WORKER_TIMEOUT_S}]")

    barrier = threading.Barrier(len(callables), timeout=barrier_timeout_s)
    results: list[dict[str, Any]] = [
        {"worker_index": i, "ok": False, "unfinished": True, "error_type": "NotStarted", "error": "Worker did not complete"}
        for i in range(len(callables))
    ]

    def _worker(idx: int, fn: Callable[[], Any]) -> None:
        t0 = time.monotonic()
        try:
            barrier.wait()
            val = fn()
            results[idx] = {
                "worker_index": idx,
                "ok": True,
                "unfinished": False,
                "result": val,
                "duration_s": round(time.monotonic() - t0, 4),
            }
        except BaseException as exc:
            results[idx] = {
                "worker_index": idx,
                "ok": False,
                "unfinished": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "duration_s": round(time.monotonic() - t0, 4),
            }

    threads = [threading.Thread(target=_worker, args=(i, fn), daemon=True) for i, fn in enumerate(callables)]
    for t in threads:
        t.start()
    for idx, t in enumerate(threads):
        t.join(timeout=worker_timeout_s)
        if t.is_alive():
            results[idx] = {
                "worker_index": idx,
                "ok": False,
                "unfinished": True,
                "error_type": "WorkerTimeoutError",
                "error": f"Worker exceeded bounded timeout ({worker_timeout_s}s) and remained alive",
            }
    if raise_on_unfinished:
        assert_all_workers_finished(results)
    return results
