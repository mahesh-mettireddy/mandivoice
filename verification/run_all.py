"""Unified fail-closed runner for the MandiVoice independent verification toolkit."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFICATION_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DEFAULT_TIMEOUT_S = 120.0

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

_RAN_RE = re.compile(r"^Ran\s+(\d+)\s+tests?\s+in\s+([0-9]+(?:\.[0-9]+)?)s\s*$", re.MULTILINE)
_STATUS_LINE_RE = re.compile(r"^(OK|FAILED)(?:\s*\(([^)]*)\))?\s*$", re.MULTILINE)
_NO_TESTS_RE = re.compile(r"^NO TESTS RAN\b", re.MULTILINE)
_COUNT_KV_RE = re.compile(r"(failures|errors|skipped|expected failures|unexpected successes)=(\d+)")


def _load_statuses(status_file: Path | None = None) -> dict[str, dict[str, Any]]:
    path = status_file or (VERIFICATION_DIR / "MODULE_STATUS.json")
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    modules = data.get("modules", {})
    return modules if isinstance(modules, dict) else {}


def _detect_git_revision(repo_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return "UNKNOWN"


def parse_unittest_output(output_text: str, returncode: int) -> dict[str, int]:
    """Extract test counts from standard Python unittest output."""
    ran_matches = _RAN_RE.findall(output_text)
    tests_run = int(ran_matches[-1][0]) if ran_matches else 0

    counts = {"failures": 0, "errors": 0, "skipped": 0}
    status_matches = _STATUS_LINE_RE.findall(output_text)
    if status_matches:
        status_word, details = status_matches[-1]
        for key, num_str in _COUNT_KV_RE.findall(details or ""):
            if key in counts:
                counts[key] = int(num_str)
        if status_word == "FAILED" and counts["failures"] == 0 and counts["errors"] == 0:
            counts["failures"] = 1
    elif returncode != 0:
        counts["errors"] = 1

    if _NO_TESTS_RE.search(output_text):
        tests_run = 0

    return {
        "tests_run": tests_run,
        "failures": counts["failures"],
        "errors": counts["errors"],
        "skipped": counts["skipped"],
    }


def run_module(
    key: str,
    *,
    quiet: bool = False,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    repo_root: Path | None = None,
    modules_map: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Execute one verification module's unittest suite with timeout and count checks."""
    active_modules = modules_map or MODULES
    root = repo_root or REPO_ROOT
    meta = active_modules[key]
    rel_dir = meta["dir"]
    mod_dir = root / rel_dir
    tests = sorted(mod_dir.glob("test_*.py")) if mod_dir.exists() else []
    if not tests:
        return {
            "module": key,
            "name": meta["name"],
            "gate": meta["gate"],
            "execution_status": "NOT_IMPLEMENTED",
            "exit_code": None,
            "tests_run": 0,
            "failures": 0,
            "errors": 0,
            "skipped": 0,
            "duration_s": 0.0,
            "reason": f"No test_*.py files found in {rel_dir}",
        }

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
    cmd_str = f"python -m unittest discover -s {rel_dir} -p test_*.py -v"
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            text=True,
            capture_output=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - t0, 4)
        stderr_tail = ""
        if exc.stderr:
            raw = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
            stderr_tail = raw[-500:]
        return {
            "module": key,
            "name": meta["name"],
            "gate": meta["gate"],
            "execution_status": "TIMEOUT",
            "exit_code": 124,
            "tests_run": 0,
            "failures": 0,
            "errors": 1,
            "skipped": 0,
            "duration_s": elapsed,
            "command": cmd_str,
            "timed_out": True,
            "timeout_s": timeout_s,
            "timeout_diagnostic": f"Subprocess exceeded {timeout_s}s timeout. {stderr_tail}".strip(),
        }

    elapsed = round(time.monotonic() - t0, 4)
    if not quiet:
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)

    combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    parsed = parse_unittest_output(combined, proc.returncode)
    tests_run = parsed["tests_run"]
    failures = parsed["failures"]
    errors = parsed["errors"]
    skipped = parsed["skipped"]

    reasons: list[str] = []
    if proc.returncode != 0:
        reasons.append(f"Process exited with code {proc.returncode}")
    if tests_run == 0:
        reasons.append("Zero tests executed")
    if failures > 0:
        reasons.append(f"{failures} test failure(s)")
    if errors > 0:
        reasons.append(f"{errors} test error(s)")
    if skipped > 0:
        reasons.append(f"{skipped} skipped test(s) not permitted for acceptance")

    passed = (
        proc.returncode == 0
        and tests_run > 0
        and failures == 0
        and errors == 0
        and skipped == 0
    )
    exit_code = proc.returncode if passed else (proc.returncode if proc.returncode != 0 else 1)

    result: dict[str, Any] = {
        "module": key,
        "name": meta["name"],
        "gate": meta["gate"],
        "execution_status": "PASS" if passed else "FAIL",
        "exit_code": exit_code,
        "tests_run": tests_run,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "duration_s": elapsed,
        "command": cmd_str,
    }
    if reasons:
        result["reason"] = "; ".join(reasons)
    return result


def run_suite(
    *,
    module: str | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    quiet: bool = False,
    repo_root: Path | None = None,
    status_file: Path | None = None,
    modules_map: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Run all required modules (or one requested module) and aggregate fail closed."""
    if timeout_s <= 0:
        raise ValueError(f"timeout_s must be > 0, got {timeout_s!r}")

    active_modules = modules_map or MODULES
    root = repo_root or REPO_ROOT
    execution_scope = "PARTIAL_MODULE" if module else "FULL_SUITE"
    targets = [module] if module else list(active_modules.keys())
    statuses = _load_statuses(status_file)
    revision = _detect_git_revision(root)

    results: list[dict[str, Any]] = []
    stale_modules: list[str] = []
    total_tests = 0
    total_failures = 0
    total_errors = 0
    total_skipped = 0
    total_duration_s = 0.0
    any_failed = False

    for key in targets:
        res = run_module(
            key,
            quiet=quiet,
            timeout_s=timeout_s,
            repo_root=root,
            modules_map=active_modules,
        )
        claimed_state = str(statuses.get(key, {}).get("implementation_status", "UNKNOWN"))
        stale = claimed_state in {"VERIFIED", "BUILT", "COMPLETE"} and res["execution_status"] != "PASS"
        if stale:
            stale_modules.append(key)

        res["implementation_status"] = claimed_state
        res["stale_status_detected"] = stale
        results.append(res)

        total_tests += int(res.get("tests_run", 0))
        total_failures += int(res.get("failures", 0))
        total_errors += int(res.get("errors", 0))
        total_skipped += int(res.get("skipped", 0))
        total_duration_s += float(res.get("duration_s", 0.0))

        # Fail closed on ANY module that is not PASS (including NOT_IMPLEMENTED / TIMEOUT / FAIL)
        if res["execution_status"] != "PASS":
            any_failed = True

    all_required_present = set(targets) == set(active_modules.keys())
    complete_toolkit_accepted = (
        execution_scope == "FULL_SUITE"
        and all_required_present
        and not any_failed
        and not stale_modules
        and total_tests > 0
        and total_failures == 0
        and total_errors == 0
        and total_skipped == 0
    )

    return {
        "tested_revision": revision,
        "execution_scope": execution_scope,
        "required_modules": list(active_modules.keys()),
        "executed_modules": targets,
        "total_tests": total_tests,
        "total_failures": total_failures,
        "total_errors": total_errors,
        "total_skipped": total_skipped,
        "total_duration_s": round(total_duration_s, 4),
        "stale_status_detected": bool(stale_modules),
        "stale_status_modules": stale_modules,
        "complete_toolkit_accepted": complete_toolkit_accepted,
        "exit_code": 1 if any_failed else 0,
        "toolkit_note": "Standalone verification toolkit checks only; external C1 integration checks remain separate.",
        "results": results,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run standalone verification toolkit modules (fail-closed)."
    )
    parser.add_argument(
        "--module",
        choices=list(MODULES.keys()),
        help="Run a single module instead of all required modules (marks execution_scope=PARTIAL_MODULE).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help=f"Per-module subprocess timeout in seconds (default: {DEFAULT_TIMEOUT_S}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON summary after execution.",
    )
    parser.add_argument(
        "--with-mutations",
        action="store_true",
        help="Also run the targeted adversarial mutation suite after module tests.",
    )
    args = parser.parse_args(argv)

    summary = run_suite(
        module=args.module,
        timeout_s=args.timeout,
        quiet=args.json,
    )

    mutation_report: dict[str, Any] | None = None
    if args.with_mutations:
        from verification.mutation_suite import run_mutation_suite

        mutation_report = run_mutation_suite()
        summary["mutation_suite"] = mutation_report
        if not mutation_report.get("passed"):
            summary["complete_toolkit_accepted"] = False
            summary["exit_code"] = 1

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print("\n=== MandiVoice Verification Toolkit Summary ===")
        print(
            f"Scope: {summary['execution_scope']} | Revision: {summary['tested_revision']} | "
            f"Tests: {summary['total_tests']} | Failures: {summary['total_failures']} | "
            f"Errors: {summary['total_errors']} | Skipped: {summary['total_skipped']} | "
            f"Duration: {summary['total_duration_s']}s"
        )
        for item in summary["results"]:
            stale_tag = " [STALE_STATUS]" if item.get("stale_status_detected") else ""
            print(
                f"- {item['module']:10s} | impl={item['implementation_status']:11s} | "
                f"exec={item['execution_status']:15s} | tests={item['tests_run']:2d}{stale_tag}"
            )
        if mutation_report is not None:
            print(
                f"- mutations  | detected={mutation_report['detected_mutants']}/"
                f"{mutation_report['targeted_mutants']} | surviving={mutation_report['surviving_mutants']}"
            )
        print(f"Complete Toolkit Accepted: {summary['complete_toolkit_accepted']}")

    return int(summary["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
