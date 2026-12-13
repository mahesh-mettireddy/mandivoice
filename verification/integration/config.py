"""Strict safety and environment configuration for the C1 acceptance harness."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlparse

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class HarnessConfigError(ValueError):
    """Raised when target safety, isolation, or database configuration is unsafe/invalid."""


class BlockedExternalDependency(RuntimeError):
    """Raised cleanly when C1 app, disposable PG16, or browser target is unavailable."""

    def __init__(self, dependency: str, reason: str) -> None:
        super().__init__(f"{dependency}: {reason}")
        self.dependency = dependency
        self.reason = reason


@dataclass(frozen=True)
class TargetConfig:
    """Target configuration enforcing local/disposable isolation and explicit mutation opt-in."""

    base_url: str | None = None
    pg_dsn: str | None = None
    pg_container_name: str | None = None
    expected_revision: str | None = None
    expected_service: str = "mandivoice"
    request_timeout_s: float = 10.0
    max_get_retries: int = 2
    allow_http_redirects: bool = False
    allow_remote_disposable: bool = False
    disposable_env_confirmed: bool = False
    allow_mutation_tests: bool = False
    run_id: str = field(default_factory=lambda: f"mvtest_{uuid.uuid4().hex[:10]}")

    def __post_init__(self) -> None:
        if self.request_timeout_s <= 0 or self.request_timeout_s > 60:
            raise HarnessConfigError(f"request_timeout_s out of (0, 60] bounds: {self.request_timeout_s!r}")
        if self.max_get_retries < 0 or self.max_get_retries > 5:
            raise HarnessConfigError(f"max_get_retries out of [0, 5]: {self.max_get_retries!r}")
        if not isinstance(self.run_id, str) or not self.run_id.strip():
            raise HarnessConfigError("run_id must be a non-empty string")

        if self.base_url is not None:
            parsed = urlparse(self.base_url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise HarnessConfigError(f"Invalid base_url: {self.base_url!r}")
            host = parsed.hostname.casefold()
            if host not in LOCAL_HOSTS:
                if not (self.allow_remote_disposable and self.disposable_env_confirmed):
                    raise HarnessConfigError(
                        f"Refusing non-local target {host!r} without explicit allow_remote_disposable=True and disposable_env_confirmed=True"
                    )

        if self.pg_dsn is not None:
            low = self.pg_dsn.strip().casefold()
            if low.startswith("sqlite") or ":memory:" in low:
                raise HarnessConfigError("SQLite / in-memory database is strictly forbidden as PG16 substitute (C05/C15)")
            if not (low.startswith("postgresql://") or low.startswith("postgres://") or low.startswith("postgresql+psycopg://")):
                raise HarnessConfigError("pg_dsn must use a PostgreSQL DSN scheme")
            parsed_pg = urlparse(self.pg_dsn)
            pg_host = (parsed_pg.hostname or "").casefold()
            if pg_host and pg_host not in LOCAL_HOSTS and not self.disposable_env_confirmed:
                raise HarnessConfigError(
                    f"Refusing non-local PostgreSQL host {pg_host!r} without disposable_env_confirmed=True"
                )
            db_name = (parsed_pg.path or "").lstrip("/").casefold()
            if not self.disposable_env_confirmed and not any(
                tok in db_name for tok in ("test", "disposable", "temp", "sandbox", "ci")
            ):
                raise HarnessConfigError(
                    f"Database name {db_name!r} does not look disposable; set disposable_env_confirmed=True only on a verified disposable instance"
                )

    def require_api_target(self) -> str:
        if not self.base_url:
            raise BlockedExternalDependency("C1_API_UNAVAILABLE", "No C1 base_url configured (set MANDIVOICE_TEST_BASE_URL).")
        if not self.disposable_env_confirmed:
            raise BlockedExternalDependency(
                "DISPOSABLE_ENV_NOT_CONFIRMED",
                "Refusing acceptance execution without disposable_env_confirmed=True.",
            )
        return self.base_url.rstrip("/")

    def require_mutation_allowed(self) -> None:
        self.require_api_target()
        if not self.allow_mutation_tests:
            raise BlockedExternalDependency(
                "MUTATION_TESTS_DISABLED",
                "Mutating API/DB tests require explicit allow_mutation_tests=True.",
            )

    def actor_username(self, role_prefix: str) -> str:
        clean = "".join(ch for ch in role_prefix.lower() if ch.isalnum() or ch == "_")
        return f"{clean}_{self.run_id}"


def load_target_config_from_env() -> TargetConfig:
    """Construct TargetConfig strictly from environment variables (safe defaults)."""
    def _env_bool(name: str) -> bool:
        return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")

    return TargetConfig(
        base_url=os.environ.get("MANDIVOICE_TEST_BASE_URL") or None,
        pg_dsn=os.environ.get("MANDIVOICE_TEST_PG_DSN") or None,
        pg_container_name=os.environ.get("MANDIVOICE_TEST_PG_CONTAINER") or None,
        expected_revision=os.environ.get("MANDIVOICE_EXPECTED_REVISION") or None,
        allow_remote_disposable=_env_bool("MANDIVOICE_ALLOW_REMOTE_DISPOSABLE"),
        disposable_env_confirmed=_env_bool("MANDIVOICE_DISPOSABLE_ENV"),
        allow_mutation_tests=_env_bool("MANDIVOICE_ALLOW_MUTATIONS"),
    )
