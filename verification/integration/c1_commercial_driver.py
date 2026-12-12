"""C1 + PostgreSQL 16 commercial transaction & concurrency driver (C03/C05/C06/C07/C11/C15).

NOTE: Real concurrency and schema tests require BOTH a running disposable C1
API server and a disposable PostgreSQL 16 database. When either is unavailable,
this driver fails closed with BlockedExternalDependency (NOT_RUN).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder
from verification.integration.pg_harness import Postgres16Harness

COMP_CASE_IDS: tuple[str, ...] = tuple(f"COMP-{i:02d}" for i in range(1, 21)) + ("DB-SCHEMA",)

# Complete 26 tables specified verbatim in frozen C05 (07_DATABASE_ERD_AND_CONCURRENCY.md)
REQUIRED_C05_TABLES: tuple[str, ...] = (
    "users",
    "sessions",
    "profiles",
    "localities",
    "commodities",
    "commodity_aliases",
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

# Tables required by C05 to carry CHECK constraints and indexes
REQUIRED_C05_CHECK_TABLES: tuple[str, ...] = ("listings", "buyer_goals", "offer_terms", "agreements")
REQUIRED_C05_INDEX_TABLES: tuple[str, ...] = (
    "commodity_aliases",
    "market_observations",
    "listings",
    "offers",
    "proposals",
    "partial_consents",
    "agreements",
    "idempotency",
    "activity_events",
)


@dataclass(frozen=True)
class C1CommercialDriver:
    """Adapter binding COMP-01..COMP-20 and C05 PG16 checks to a disposable C1 + PG16 target."""

    config: TargetConfig
    pg: Postgres16Harness

    def verify_prerequisites(self) -> dict[str, Any]:
        """Require BOTH disposable PG16 and disposable C1 target before claiming live DB verification."""
        self.config.require_mutation_allowed()
        pg_ver = self.pg.ensure_ready()
        client = UserSessionClient(self.config, label="preflight")
        ident = client.verify_target_identity()
        return {"pg_version": pg_ver, "c1_identity": ident}

    def check_c05_schema_constraints(self, *, require_c1_api: bool = True) -> dict[str, Any]:
        """Verify all 26 C05 tables, migration version, 0 CASCADE FKs, CHECK constraints & indexes on PG16."""
        self.pg.ensure_ready()
        if require_c1_api:
            UserSessionClient(self.config, label="schema_preflight").verify_target_identity()

        tables_res = self.pg.check_c07_constraints_present(REQUIRED_C05_TABLES)
        alembic_tbl = int(
            self.pg.scalar_query(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name='alembic_version';"
            )
            or "0"
        )
        alembic_rev_count = 0
        if alembic_tbl == 1:
            alembic_rev_count = int(self.pg.scalar_query("SELECT count(*) FROM alembic_version;") or "0")

        fk_cascade_count = int(
            self.pg.scalar_query(
                "SELECT count(*) FROM information_schema.referential_constraints WHERE delete_rule='CASCADE' AND constraint_schema='public';"
            )
            or "0"
        )
        check_counts: dict[str, int] = {}
        for tbl in REQUIRED_C05_CHECK_TABLES:
            check_counts[tbl] = int(
                self.pg.scalar_query(
                    f"SELECT count(*) FROM pg_constraint c JOIN pg_class r ON c.conrelid=r.oid WHERE c.contype='c' AND r.relname='{tbl}';"
                )
                or "0"
            )
        index_counts: dict[str, int] = {}
        for tbl in REQUIRED_C05_INDEX_TABLES:
            index_counts[tbl] = int(
                self.pg.scalar_query(
                    f"SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND tablename='{tbl}';"
                )
                or "0"
            )
        partial_consent_uniq = int(
            self.pg.scalar_query(
                "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND tablename='partial_consents' AND indexdef ILIKE '%UNIQUE%' AND indexdef ILIKE '%bound_offer_id%';"
            )
            or "0"
        )

        valid = bool(
            tables_res["all_present"]
            and alembic_tbl == 1
            and alembic_rev_count >= 1
            and fk_cascade_count == 0
            and all(v >= 1 for v in check_counts.values())
            and all(v >= 1 for v in index_counts.values())
            and partial_consent_uniq >= 1
        )
        return {
            "tables": tables_res,
            "alembic_migrated": alembic_tbl == 1 and alembic_rev_count >= 1,
            "unexpected_cascade_fks": fk_cascade_count,
            "check_constraints_by_table": check_counts,
            "indexes_by_table": index_counts,
            "partial_consent_unique_index_count": partial_consent_uniq,
            "valid": valid,
        }

    def run_live_suite(self, case_runners: Mapping[str, Callable[[C1CommercialDriver], None]] | None = None) -> tuple[dict[str, Any], int]:
        recorder = SuiteRunRecorder(
            suite_name="c1_concurrency_pg16",
            scope="C1_PG16_CONCURRENCY",
            run_id=self.config.run_id,
            target_revision=self.config.expected_revision,
            expected_case_ids=COMP_CASE_IDS,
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
                    res = self.check_c05_schema_constraints(require_c1_api=True)
                    if res["valid"]:
                        recorder.record_case(
                            cid,
                            "PASS",
                            assertions=[
                                "All 26 C05 tables (including commodity_aliases) present",
                                "alembic_version populated, 0 CASCADE FKs, CHECK/UNIQUE/index constraints verified",
                            ],
                            detail=res,
                        )
                    else:
                        recorder.record_case(cid, "FAIL", detail=res, error="Missing C05 tables, migrations, checks, indexes, or prohibited CASCADE FK")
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
