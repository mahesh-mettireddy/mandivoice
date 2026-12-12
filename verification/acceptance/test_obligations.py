"""Tests for Frozen Acceptance Obligations Matrix and 44-item Disposition Register."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from verification.acceptance.matrix import (
    ALL_GATES,
    MatrixValidationError,
    load_and_validate_disposition,
    load_and_validate_obligations,
)


class AcceptanceObligationsAndDispositionTests(unittest.TestCase):
    def test_disposition_register_covers_all_44_review_ids(self) -> None:
        disp = load_and_validate_disposition()
        self.assertEqual(disp["total_review_items"], 44)
        self.assertEqual(disp["summary"]["CONFIRMED_FIXED"], 44)
        self.assertEqual(len(disp["items"]), 44)

    def test_obligations_matrix_validates_and_covers_all_gates_and_layers(self) -> None:
        mat = load_and_validate_obligations()
        self.assertEqual(mat["total_obligations"], 70)
        self.assertEqual(tuple(mat["gates_covered"]), ALL_GATES)
        self.assertEqual(mat["c1_execution_counts"]["PASS"], 0)
        self.assertEqual(mat["c1_acceptance_pass_pct"], 0.0)
        self.assertTrue(bool(mat.get("docs_zip_sha256")))
        ids = {r["obligation_id"] for r in mat["obligations"]}
        for pfx, count in (("OBL_H", 4), ("OBL_V", 7), ("OBL_U", 5), ("OBL_P", 3)):
            for i in range(1, count + 1):
                self.assertIn(f"{pfx}{i:02d}", ids)
        self.assertIn("COMP_01", json.dumps(mat["obligations"]))
        self.assertIn("COMP_20", json.dumps(mat["obligations"]))

    def test_rejects_false_c1_pass_without_built_implementation(self) -> None:
        raw = json.loads(
            (Path(__file__).resolve().parent / "obligations.json").read_text(encoding="utf-8")
        )
        raw["obligations"][6]["c1_execution_status"] = "PASS"
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad_obligations.json"
            p.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(MatrixValidationError):
                load_and_validate_obligations(p)

    def test_rejects_broken_test_ref_file_missing_ast_symbol_or_non_md_manual(self) -> None:
        raw = json.loads(
            (Path(__file__).resolve().parent / "obligations.json").read_text(encoding="utf-8")
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad_ref.json"

            # 1. Missing AST symbol
            case_sym = json.loads(json.dumps(raw))
            case_sym["obligations"][6]["test_ref"] = "verification/integration/comp_assertions.py::nonexistent_symbol"
            p.write_text(json.dumps(case_sym), encoding="utf-8")
            with self.assertRaises(MatrixValidationError):
                load_and_validate_obligations(p)

            # 2. Missing file
            case_file = json.loads(json.dumps(raw))
            case_file["obligations"][0]["test_ref"] = "verification/nonexistent_test.py"
            p.write_text(json.dumps(case_file), encoding="utf-8")
            with self.assertRaises(MatrixValidationError):
                load_and_validate_obligations(p)

            # 3. MANUAL_HUMAN pointing to .py instead of .md
            case_man = json.loads(json.dumps(raw))
            man_row = next(r for r in case_man["obligations"] if r["layer"] == "MANUAL_HUMAN")
            man_row["test_ref"] = "verification/run_all.py"
            p.write_text(json.dumps(case_man), encoding="utf-8")
            with self.assertRaises(MatrixValidationError):
                load_and_validate_obligations(p)

    def test_rejects_duplicate_obligation_id_or_missing_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dup.json"
            p.write_text(
                json.dumps(
                    {
                        "obligations": [
                            {
                                "obligation_id": "X1",
                                "title": "T",
                                "layer": "UNIT",
                                "gates": ["G01"],
                                "clauses": ["C03"],
                                "risk": "P0",
                                "owner": "A",
                                "required_env": "Py",
                                "adapter_dependency": "None",
                                "test_ref": "test.py",
                                "expected_assertions": ["ok"],
                                "implementation_status": "BUILT",
                                "standalone_test_status": "PASS",
                                "c1_execution_status": "NOT_RUN",
                                "c1_blocker": "C1_UNAVAILABLE",
                            },
                            {
                                "obligation_id": "X1",
                                "title": "T2",
                                "layer": "UNIT",
                                "gates": ["G02"],
                                "clauses": ["C03"],
                                "risk": "P0",
                                "owner": "A",
                                "required_env": "Py",
                                "adapter_dependency": "None",
                                "test_ref": "test.py",
                                "expected_assertions": ["ok"],
                                "implementation_status": "BUILT",
                                "standalone_test_status": "PASS",
                                "c1_execution_status": "NOT_RUN",
                                "c1_blocker": "C1_UNAVAILABLE",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(MatrixValidationError):
                load_and_validate_obligations(p)


if __name__ == "__main__":
    unittest.main()
