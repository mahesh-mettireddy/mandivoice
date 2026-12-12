"""Unified runner for the MandiVoice independent verification toolkit."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFICATION_DIR = Path(__file__).resolve().parent

MODULES: dict[str, dict[str, str]] = {
    "oracle": {
        "name": "Module 1 — Independent Procurement Reference Oracle",
        "dir": "verification/oracle",
        "gate": "G05",
    },
    "voice": {
        "name": "Module 2 — Multilingual Extraction Verification",
        "dir": "verification/voice",
        "gate": "G02",
    },
    "challenges": {
        "name": "Module 3 — Off-Script Mentor Challenge Suite",
        "dir": "verification/challenges",
        "gate": "G01-G11",
    },
    "market": {
        "name": "Module 4 — Market-Data Integrity Checker",
        "dir": "verification/market",
        "gate": "G03",
    },
    "reporting": {
        "name": "Module 5 — Acceptance Evidence & Reporting",
        "dir": "verification/reporting",
        "gate": "G01-G11",
    },
    "responsive": {
        "name": "Module 6 — Responsive UI & Accessibility Verification",
        "dir": "verification/responsive",
        "gate": "G10",
    },
}


def _load_statuses() -> dict[str, dict[str, str]]:
    status_file = VERIFICATION_DIR / "MODULE_STATUS.json"
    if not status_file.exists():
        return {}
    data = json.loads(status_file.read_text(encoding="utf-8"))
    return data.get("modules", {})


def run_module(key: str, *, quiet: bool = False) -> dict[str, object]:
    meta = MODULES[key]
    mod_dir = REPO_ROOT / meta["dir"]
    tests = sorted(mod_dir.glob("test_*.py")) if mod_dir.exists() else []
    if not tests:
        return {
            "module": key,
            "name": meta["name"],
            "gate": meta["gate"],
            "execution_status": "NOT_IMPLEMENTED",
            "exit_code": None,
        }

    rel_dir = meta["dir"]
    cmd = [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        rel_dir,
        "-p",
        "test_*.py",
        "-v",
    ]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), text=True, capture_output=quiet)
    return {
        "module": key,
        "name": meta["name"],
        "gate": meta["gate"],
        "execution_status": "PASS" if proc.returncode == 0 else "FAIL",
        "exit_code": proc.returncode,
        "command": f"python -m unittest discover -s {rel_dir} -p test_*.py -v",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run standalone verification toolkit modules."
    )
    parser.add_argument(
        "--module",
        choices=list(MODULES.keys()),
        help="Run a single module instead of all implemented modules.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON summary after execution.",
    )
    args = parser.parse_args(argv)

    targets = [args.module] if args.module else list(MODULES.keys())
    statuses = _load_statuses()
    results: list[dict[str, object]] = []
    any_failed = False

    for key in targets:
        res = run_module(key, quiet=args.json)
        mod_state = statuses.get(key, {}).get("implementation_status", "UNKNOWN")
        res["implementation_status"] = mod_state
        results.append(res)
        if res["execution_status"] == "FAIL":
            any_failed = True
        if args.module and res["execution_status"] == "NOT_IMPLEMENTED":
            any_failed = True

    summary = {
        "toolkit_note": "Standalone verification toolkit checks only; external C1 integration checks remain separate.",
        "results": results,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print("\n=== MandiVoice Verification Toolkit Summary ===")
        for item in results:
            print(
                f"- {item['module']:10s} | impl={item['implementation_status']:11s} | exec={item['execution_status']}"
            )

    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
