"""C1 + PostgreSQL 16 commercial transaction & concurrency driver (C03/C05/C06/C07/C11/C15).

NOTE: Real concurrency tests require a running disposable C1 API server and a
disposable PostgreSQL 16 database. When either is unavailable, this driver fails
closed with BlockedExternalDependency (recorded NOT_RUN), never substituting mocks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import EXIT_BLOCKED, SuiteRunRecorder
from verification.integration.pg_harness import Postgres16Harness

COMP_CASE_IDS: tuple[str, ...] = tuple(f"COMP-{i:02d}" for i in range(1, 21)) + ("DB-SCHEMA",)

REQUIRED_C05_TABLES: tuple[str, ...] = (
    "users",
    "sessions",
    "profiles",
    "localities",
    "commodities",
    "varieties",
    "market_observations",
    "produce_drafts",
    "listings",
    "buyer_goals",
    "goal_suppliers",
    "demands",
    "quote_batches",
    "quote_rows",
    "conversations",
    "turns",
    "offers",
    "offer_terms",
    "proposals",
    "partial_consents",
    "offer_approvals",
    "agreements",
    "idempotency",
    "activity_events",
    "request_metrics",
)


@dataclass(frozen=True)
class C1CommercialDriver:
    """Adapter binding COMP-01..COMP-20 and C05 PG16 checks to a disposable C1 + PG16 target."""

    config: TargetConfig
    pg: Postgres16Harness

    def verify_prerequisites(self) -> dict[str, Any]:
        self.config.require_mutation_allowed()
        pg_ver = self.pg.ensure_ready()
        client = UserSessionClient(self.config, label="preflight")
        ident = client.verify_target_identity()
        return {"pg_version": pg_ver, "c1_identity": ident}

    def check_c05_schema_constraints(self) -> dict[str, Any]:
        tables_res = self.pg.check_c05_constraints_present if False else self.pg.check_c07_constraints_present(REQUIRED_C05_TABLES)
        fk_restrict_count = int(
            self.pg.scalar_query(
                "SELECT count(*) FROM information_schema.referential_constraints WHERE delete_rule='CASCADE' AND constraint_schema='public';"
            )
            or "0"
        )
        return {
            "tables": tables_res,
            "unexpected_cascade_fks": fk_restrict_count,
            "valid": bool(tables_res["all_present"] and fk_restrict_count == 0),
        }

    def run_live_suite(self, case_runners: Mapping[str, Callable[[C1CommercialDriver], None]] | None = None) -> tuple[dict[str, Any], int]:
        recorder = SuiteRunRecorder(
            suite_name="c1_concurrency_pg16",
            scope="C1_PG16_CONCURRENCY",
            run_id=self.config.run_id,
            target_revision=self.config.expected_revision,
        )
        try:
            self.verify_prerequisites()
        except BlockedExternalDependency as exc:
            for cid in COMP_CASE_IDS:
                recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
            _, summary, ec = recorder.write_artifacts() if self.config.disposable_env_confirmed else (None, *recorder.summarize())
            return summary, ec

        runners = case_runners or {}
        for cid in COMP_CASE_IDS:
            if cid == "DB-SCHEMA":
                try:
                    res = self.check_c05_schema_constraints()
                    if res["valid"]:
                        recorder.record_case(cid, "PASS", assertions=["All 25 C05 tables present, 0 CASCADE FKs"], detail=res)
                    else:
                        recorder.record_case(cid, "FAIL", detail=res, error="Missing C05 tables or prohibited CASCADE FK")
                except Exception as exc:
                    recorder.record_case(cid, "FAIL", error=str(exc))
            elif cid in runners:
                try:
                    runners[cid](self)
                    recorder.record_case(cid, "PASS", assertions=[f"Live C1+PG16 execution of {cid} succeeded"])
                except Exception as exc:
                    recorder.record_case(cid, "FAIL", error=str(exc))
            else:
                recorder.record_case(
                    cid,
                    "NOT_RUN",
                    error="Awaiting live C1 OpenAPI/test-seam binding for execution against running C1 instance.",
                )

        return recorder.summarize()
