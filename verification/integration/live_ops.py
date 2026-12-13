"""Disposable operations probes. All process and database targets must be local."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from urllib.parse import urlparse
from uuid import uuid4

from . import ops_security_load_suite as check
from .config import BlockedExternalDependency
from .live_commerce import expect, local_app
from .api_client import UserSessionClient


def checkout(root, revision):
    if not root or root.resolve() != Path(__file__).resolve().parents[2]:
        raise BlockedExternalDependency(
            "CHECKOUT", "Requires a clean, matching candidate checkout"
        )
    if subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip() != revision or subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=root
    ):
        raise BlockedExternalDependency("CHECKOUT", "Wrong or dirty candidate")


def runtime_scan(root):
    project = tomllib.loads((root / "backend/pyproject.toml").read_text())["project"]
    deps = project["dependencies"] + project["optional-dependencies"]["voice"]
    deps.extend(
        pkg["name"]
        for pkg in tomllib.loads((root / "backend/uv.lock").read_text())["package"]
    )
    deps.extend(
        json.loads((root / "frontend/package-lock.json").read_text())["packages"].keys()
    )
    modules = []
    keys = []
    for path in (root / "backend").glob("*/**/*.py"):
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        modules.append(path.stem)
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                modules.append(node.module or "")
            elif isinstance(node, ast.Import):
                modules.extend(a.name for a in node.names)
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.fullmatch(r"[A-Z][A-Z0-9_]+", node.value)
            ):
                keys.append(node.value)
    for path in [
        root / ".env.example",
        root / "docker-compose.yml",
        *root.glob("compose.*.yaml"),
    ]:
        keys.extend(re.findall(r"^\s*([A-Z][A-Z0-9_]+)\s*[:=]", path.read_text(), re.M))
    expect(
        {"google_gemini", "google_speech"} <= set(modules)
        and "google-genai" in deps
        and "LLM_PROVIDER" in keys,
        "Missing Google runtime",
    )
    check.assert_p01_google_only_dependencies(deps, keys, modules)
    return {
        "google_only": not any(
            bad in name.casefold()
            for name in deps + keys + modules
            for bad in check.PROHIBITED_RUNTIME_PACKAGES
        ),
        "dependency_entries": len(deps),
        "module_entries": len(modules),
        "config_names": len(set(keys)),
    }


def compose(root, config):
    audit = check.audit_deployment_and_docker_contracts(root)
    expect(audit["status"] == "PASS", "Container security audit failed")
    if os.getenv("MANDIVOICE_VERIFY_COMPOSE") != "true":
        raise BlockedExternalDependency(
            "COMPOSE_OPT_IN",
            "Set MANDIVOICE_VERIFY_COMPOSE=true for rootless disposable build",
        )
    env = {
        k: os.environ[k]
        for k in (
            "HOME",
            "PATH",
            "DOCKER_HOST",
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "NO_PROXY",
            "https_proxy",
            "http_proxy",
            "no_proxy",
            "SSL_CERT_FILE",
            "XDG_RUNTIME_DIR",
            "MANDIVOICE_VERIFY_COMPOSE",
        )
        if k in os.environ
    }
    if env.get("DOCKER_HOST") and not env["DOCKER_HOST"].startswith("unix://"):
        raise BlockedExternalDependency("LOCAL_DOCKER", "Local Docker socket required")
    env.update(
        MANDIVOICE_EXPECTED_REVISION=config.expected_revision, DOCKER_CONTEXT="default"
    )
    # Preserve a local rootless socket. Never inherit a remote Docker context.
    if "DOCKER_HOST" in env:
        del env["DOCKER_CONTEXT"]
    result = subprocess.run(
        ["bash", "verification/integration/compose_probe.sh"],
        cwd=root,
        env=env,
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=600,
    )
    return dict(audit, compose_exit=result.returncode)


def load(t):
    goal = t.goal()
    clients = []
    for source, uid in ((t.seller, t.s["user_id"]), (t.buyer, t.b["user_id"])):
        for _ in range(10):
            client = UserSessionClient(t.driver.config)
            for c in source.cookie_jar:
                client.cookie_jar.set_cookie(c)
            clients.append((client, uid))

    def worker(index):
        client, uid = clients[(index % 2) * 10 + index // 2]
        own = client.me()
        view = client.request("GET", "/api/v1/buyer/goals/" + goal["id"])
        ok = own.status == 200 and own.json_data["user_id"] == uid
        if uid == t.b["user_id"]:
            ok = ok and view.status == 200 and view.json_data["id"] == goal["id"]
        else:
            ok = (
                ok
                and view.status in (403, 404)
                and "budget_paise" not in view.body_text
            )
        return ok, "identity_or_scope"

    sample = check.run_bounded_local_load(worker)
    expect(
        sample["sample_count"] == 20 and sample["error_count"] == 0,
        "Workflow load isolation failed",
    )
    return dict(sample, error_rate=sample["error_count"] / sample["sample_count"])


def outage(t):
    """Real connection refusal at the process boundary without stopping any shared service."""
    import socket

    token = local_app(t)
    from adapters import farmer_data, farmer_http, wishu_http, access
    from bootstrap import app as bootstrap
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from unittest.mock import patch

    expect(
        not wishu_http.gateway.models
        and not wishu_http.gateway.listeners
        and not wishu_http.gateway.speaker,
        "Use an unconfigured provider profile",
    )
    with (
        socket.socket() as bound,
        TestClient(
            bootstrap.app,
            base_url="http://127.0.0.1",
            cookies={"mv_session": token},
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": t.seller.csrf_token},
        ) as c,
    ):
        bound.bind(("127.0.0.1", 0))
        port = bound.getsockname()[1]
        ready = c.get("/api/v1/health/ready").status_code
        with (
            patch.dict(
                os.environ,
                MARKET_LIVE="1",
                AGMARKNET_API_KEY="fixture",
                NO_PROXY="127.0.0.1",
            ),
            patch.object(
                farmer_data, "OFFICIAL", f"http://127.0.0.1:{port}/unreachable"
            ),
            patch.object(farmer_http, "_attempts", {}),
        ):
            ref = c.get(
                "/api/v1/market/references",
                params=dict(commodity_id=t.crop, locality_id=t.s["locality_id"]),
            )
            expect(
                ref.status_code == 200 and ref.json()["refresh"] == "UNAVAILABLE",
                "Upstream did not fail",
            )
        caps = c.get("/api/v1/capabilities").json()

        def draft():
            return c.post(
                "/api/v1/seller/drafts",
                json=t.lot_fields(),
                headers={"Idempotency-Key": uuid4().hex},
            )

        saved = draft()
        expect(
            saved.status_code == 200 and saved.json()["version"] == 1,
            "Cannot draft without AI",
        )

        def count():
            return t.one(
                "SELECT count(*) AS n FROM produce_drafts WHERE seller_id=%s",
                t.s["user_id"],
            )["n"]

        before = count()
        failed = create_engine(
            access.engine.url.set(host="127.0.0.1", port=port),
            connect_args={"connect_timeout": 2},
        )
        try:
            with (
                patch.object(access, "engine", failed),
                patch.object(bootstrap, "engine", failed),
            ):
                unavailable = c.get("/api/v1/health/ready")
                write = draft()
        finally:
            failed.dispose()
        expect(
            count() == before
            and write.status_code == 503
            and "DATABASE_UNAVAILABLE" in write.text,
            "DB failure unsafe",
        )
        market = ref.json()
        check.assert_p03_core_resilience_under_ai_and_network_outage(
            ai_outage_ready_status=ready,
            ai_outage_manual_commerce_statuses=[saved.status_code],
            ai_outage_market_cache_labeled_historical_or_unavailable=market["kind"]
            in ("HISTORICAL", "RECENT_CACHED", "UNAVAILABLE"),
            ai_outage_fabricated_ai_or_price_emitted=any(
                caps[k] for k in ("llm", "stt", "tts")
            )
            or (
                market["kind"] == "UNAVAILABLE"
                and (
                    bool(market["prices"]) or market["median_paise_per_kg"] is not None
                )
            ),
            db_outage_ready_status=unavailable.status_code,
            db_outage_write_status=write.status_code,
        )
        return {
            "db_down": unavailable.status_code,
            "db_write": write.status_code,
            "ai_disabled": ready,
            "market": market["kind"],
        }


def commercial_fingerprint(conn):
    # Compare exact immutable ledger and replay records without exporting their contents.
    return tuple(
        conn.execute(query).fetchone()
        for query in (
            "SELECT count(*), md5(string_agg(to_jsonb(a)::text,',' ORDER BY id)) FROM agreements a",
            "SELECT count(*), md5(string_agg(to_jsonb(i)::text,',' ORDER BY actor_id,key)) FROM idempotency i",
        )
    )


def restore(t, availability=None):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    container = os.getenv("MANDIVOICE_RESTORE_CONTAINER", "")
    url = urlparse(t.dsn)
    if (
        not re.fullmatch(r"mv-[a-z0-9-]+-disposable", container)
        or url.hostname != "127.0.0.1"
        or url.query
    ):
        raise BlockedExternalDependency(
            "RESTORE_OPT_IN",
            "Require local disposable PG16 container name and loopback DSN",
        )
    if os.getenv("DOCKER_CONTEXT") or not os.getenv(
        "DOCKER_HOST", "unix://"
    ).startswith("unix://"):
        raise BlockedExternalDependency("LOCAL_DOCKER", "Local socket required")
    docker = ["docker"]
    if not os.getenv("DOCKER_HOST"):
        docker += ["--context", "default"]
    mapped = subprocess.check_output(
        docker + ["port", container, "5432/tcp"], text=True
    ).strip()
    expect(mapped == f"127.0.0.1:{url.port}", "Wrong restore container")
    source = url.path[1:]
    target = "mv_test_restore_" + uuid4().hex
    expect(bool(re.fullmatch("mv_test_[a-z0-9_]+", source)), "Unsafe source")
    base = docker + ["exec", "-i", container]
    ledger = "SELECT count(*) AS n,coalesce(sum(total_paise),0)::bigint AS paise FROM agreements"
    before = t.one(ledger)
    expect(before["n"] > 0, "Empty backup fixture")
    with psycopg.connect(t.dsn) as source_conn:
        source_fingerprint = commercial_fingerprint(source_conn)
    dump = subprocess.run(
        base
        + [
            "pg_dump",
            "--no-owner",
            "--no-acl",
            "-Fc",
            "-U",
            url.username,
            "-d",
            source,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
        check=True,
    ).stdout
    with psycopg.connect(t.dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        try:
            subprocess.run(
                base
                + [
                    "pg_restore",
                    "--exit-on-error",
                    "--no-owner",
                    "--no-acl",
                    "-U",
                    url.username,
                    "-d",
                    target,
                ],
                input=dump,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                timeout=60,
            )
            env = {
                "PATH": os.environ["PATH"],
                "PYTHONPATH": "backend:.",
                "DATABASE_URL": t.dsn.rsplit("/", 1)[0].replace(
                    "postgresql:", "postgresql+psycopg:", 1
                )
                + "/"
                + target,
            }
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=60,
            )
            with psycopg.connect(make_conninfo(t.dsn, dbname=target)) as other:
                n, paise = other.execute(ledger).fetchone()
                restored_fingerprint = commercial_fingerprint(other)
                expect(
                    other.execute("select version_num from alembic_version").fetchall()
                    == [("007",)],
                    "Wrong restored schema",
                )
            intact = (
                source_fingerprint == restored_fingerprint
                and result.returncode == 0
                and source_fingerprint[1][0] > 0
            )
            expect(intact, "Restored agreement or replay rows differ")
            if availability is not None:
                check.assert_backup_restore_and_readiness(
                    agreements_before=before["n"],
                    agreements_after_restore=n,
                    ledger_sum_before_paise=before["paise"],
                    ledger_sum_after_restore_paise=paise,
                    repeat_upgrade_head_exit_code=result.returncode,
                    ready_status_when_db_down=availability["db_down"],
                    ready_status_when_optional_ai_down=availability["ai_disabled"],
                )
            return {
                "agreements": n,
                "ledger_paise": paise,
                "restored_head": "007",
                "commercial_rows_intact": intact,
                "upgrade_exit": result.returncode,
            }
        finally:
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target)))
