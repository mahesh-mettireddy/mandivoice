"""Render JSON, escaped standalone HTML, and Markdown summaries from evidence reports."""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from verification.reporting.aggregator import build_acceptance_report, redact_sensitive_text
from verification.reporting.ingest import (
    parse_challenge_report_json,
    parse_junit_xml,
    parse_market_report_json,
    parse_oracle_comparison_json,
    parse_responsive_report_json,
    parse_toolkit_summary_json,
    parse_voice_eval_json,
)


def render_json_report(report: Mapping[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=False) + "\n"


def _md_cell(val: Any) -> str:
    """Sanitize untrusted values inside Markdown tables/lines (escape pipes, newlines, HTML)."""
    text = redact_sensitive_text(str(val))
    text = html.escape(text, quote=True)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown_summary(report: Mapping[str, Any]) -> str:
    lines = [
        "# MandiVoice Acceptance Evidence Report",
        "",
        f"- **Tested revision:** `{_md_cell(report.get('tested_revision'))}`",
        f"- **Verification branch:** `{_md_cell(report.get('verification_branch'))}`",
        f"- **Complete Toolkit Acceptance:** `{_md_cell(report.get('complete_toolkit_acceptance'))}`",
        f"- **Declared Scope Toolkit Status:** `{_md_cell(report.get('declared_scope_toolkit_status'))}`",
        f"- **Overall C1 Application Acceptance:** `{_md_cell(report.get('overall_c1_application_acceptance'))}`",
        "",
        "## Evidence Domains (Toolkit vs. External C1 Checks)",
        "",
        "| Domain | Status |",
        "|---|---|",
    ]
    for dom, info in report.get("evidence_domains", {}).items():
        lines.append(f"| `{_md_cell(dom)}` | `{_md_cell(info.get('status'))}` |")

    lines.extend(
        [
            "",
            "## Module Statuses (Implementation vs. Standalone Execution)",
            "",
            "| Module | Implementation | Standalone Tests | External Integration |",
            "|---|---|---|---|",
        ]
    )
    for k, m in report.get("modules", {}).items():
        lines.append(
            f"| `{_md_cell(k)}` | `{_md_cell(m.get('implementation_status'))}` | `{_md_cell(m.get('standalone_test_status'))}` | `{_md_cell(m.get('external_integration_status', 'NOT_RUN'))}` |"
        )

    lines.extend(
        [
            "",
            "## Gate Traceability (G01–G11)",
            "",
            "| Gate | Toolkit Modules | Standalone Status | C1 Application Status |",
            "|---|---|---|---|",
        ]
    )
    for gate, ginfo in report.get("gate_traceability", {}).items():
        mods = ", ".join(_md_cell(x) for x in ginfo.get("toolkit_modules", [])) or "none"
        lines.append(
            f"| `{_md_cell(gate)}` | {mods} | `{_md_cell(ginfo.get('standalone_toolkit_status'))}` | `{_md_cell(ginfo.get('c1_application_status'))}` |"
        )

    lines.extend(["", "## Known Limitations", ""])
    for lim in report.get("known_limitations", []):
        lines.append(f"- {_md_cell(lim)}")
    if report.get("outstanding_blockers"):
        lines.extend(["", "## Outstanding Blockers", ""])
        for b in report["outstanding_blockers"]:
            lines.append(f"- {_md_cell(b)}")

    return "\n".join(lines) + "\n"


def _esc(val: Any) -> str:
    return html.escape(redact_sensitive_text(str(val)), quote=True)


def render_html_report(report: Mapping[str, Any]) -> str:
    """Render standalone HTML report with strict HTML escaping against markup injection."""
    dom_rows = "\n".join(
        f"<tr><td>{_esc(dom)}</td><td><strong>{_esc(info.get('status'))}</strong></td></tr>"
        for dom, info in report.get("evidence_domains", {}).items()
    )
    mod_rows = "\n".join(
        f"<tr><td>{_esc(k)}</td><td>{_esc(m.get('implementation_status'))}</td>"
        f"<td>{_esc(m.get('standalone_test_status'))}</td>"
        f"<td>{_esc(m.get('external_integration_status', 'NOT_RUN'))}</td></tr>"
        for k, m in report.get("modules", {}).items()
    )
    gate_rows = "\n".join(
        f"<tr><td>{_esc(g)}</td><td>{_esc(', '.join(gi.get('toolkit_modules', [])) or 'none')}</td>"
        f"<td>{_esc(gi.get('standalone_toolkit_status'))}</td>"
        f"<td>{_esc(gi.get('c1_application_status'))}</td></tr>"
        for g, gi in report.get("gate_traceability", {}).items()
    )
    cmd_rows = "\n".join(
        f"<tr><td><code>{_esc(c.get('command', ''))}</code></td><td>{_esc(c.get('exit_code', ''))}</td></tr>"
        for c in report.get("commands", [])
    )
    lim_items = "\n".join(f"<li>{_esc(lim)}</li>" for lim in report.get("known_limitations", []))
    blocker_items = "\n".join(
        f"<li>{_esc(b)}</li>" for b in report.get("outstanding_blockers", [])
    ) or "<li>None recorded</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>MandiVoice Acceptance Evidence Report</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 2rem auto; max-width: 960px; color: #1b1f23; line-height: 1.5; padding: 0 1rem; }}
    h1, h2 {{ border-bottom: 1px solid #d0d7de; padding-bottom: 0.3rem; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
    th, td {{ border: 1px solid #d0d7de; padding: 0.45rem 0.65rem; text-align: left; font-size: 0.92rem; }}
    th {{ background: #f6f8fa; }}
    code {{ background: #f6f8fa; padding: 0.1rem 0.3rem; border-radius: 3px; }}
  </style>
</head>
<body>
  <h1>MandiVoice Acceptance Evidence Report</h1>
  <p><strong>Tested revision:</strong> <code>{_esc(report.get('tested_revision'))}</code> |
     <strong>Branch:</strong> <code>{_esc(report.get('verification_branch'))}</code> |
     <strong>Complete Toolkit:</strong> <code>{_esc(report.get('complete_toolkit_acceptance'))}</code> |
     <strong>Declared Scope:</strong> <code>{_esc(report.get('declared_scope_toolkit_status'))}</code> |
     <strong>Overall C1 Acceptance:</strong> <code>{_esc(report.get('overall_c1_application_acceptance'))}</code></p>

  <h2>Evidence Domains</h2>
  <table><thead><tr><th>Domain</th><th>Status</th></tr></thead><tbody>{dom_rows}</tbody></table>

  <h2>Modules (Implementation vs. Execution)</h2>
  <table><thead><tr><th>Module</th><th>Implementation</th><th>Standalone Tests</th><th>External Integration</th></tr></thead><tbody>{mod_rows}</tbody></table>

  <h2>Gate Traceability (G01–G11)</h2>
  <table><thead><tr><th>Gate</th><th>Toolkit Modules</th><th>Standalone Status</th><th>C1 App Status</th></tr></thead><tbody>{gate_rows}</tbody></table>

  <h2>Executed Commands</h2>
  <table><thead><tr><th>Command</th><th>Exit Code</th></tr></thead><tbody>{cmd_rows}</tbody></table>

  <h2>Known Limitations</h2>
  <ul>{lim_items}</ul>

  <h2>Outstanding Blockers</h2>
  <ul>{blocker_items}</ul>
</body>
</html>
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate verification evidence into JSON, HTML, and Markdown.")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--branch", default="test/verification-toolkit")
    parser.add_argument("--module-status", type=Path, default=Path("verification/MODULE_STATUS.json"))
    parser.add_argument("--toolkit-json", type=Path)
    parser.add_argument("--junit-xml", type=Path)
    parser.add_argument("--oracle-json", type=Path)
    parser.add_argument("--voice-json", type=Path)
    parser.add_argument("--challenges-json", type=Path)
    parser.add_argument("--market-json", type=Path)
    parser.add_argument("--responsive-json", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    ms_raw = json.loads(args.module_status.read_text(encoding="utf-8"))
    modules = ms_raw.get("modules", {})

    toolkit = parse_toolkit_summary_json(args.toolkit_json) if args.toolkit_json else None
    junit = parse_junit_xml(args.junit_xml) if args.junit_xml else None
    oracle_cmp = parse_oracle_comparison_json(args.oracle_json) if args.oracle_json else None
    voice = parse_voice_eval_json(args.voice_json) if args.voice_json else None
    chal = parse_challenge_report_json(args.challenges_json) if args.challenges_json else None
    market = parse_market_report_json(args.market_json) if args.market_json else None
    resp = parse_responsive_report_json(args.responsive_json) if args.responsive_json else None

    cmds: list[dict[str, Any]] = []
    if toolkit:
        for item in toolkit.get("results", []):
            if item.get("command"):
                cmds.append({"command": item["command"], "exit_code": item.get("exit_code")})

    report = build_acceptance_report(
        revision=args.revision,
        branch=args.branch,
        environment={"python": sys.version.split()[0], "platform": sys.platform},
        commands=cmds,
        module_statuses=modules,
        toolkit_summary=toolkit,
        junit_pg_integration=junit,
        oracle_comparison=oracle_cmp,
        voice_eval=voice,
        challenge_report=chal,
        market_report=market,
        responsive_report=resp,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "acceptance_evidence.json").write_text(render_json_report(report), encoding="utf-8")
    (args.out_dir / "acceptance_evidence.html").write_text(render_html_report(report), encoding="utf-8")
    (args.out_dir / "acceptance_evidence.md").write_text(render_markdown_summary(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
