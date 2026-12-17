"""Builds docs/payroll/TEST_REPORT.md from the last Playwright run (e2e/.results/results.json) and e2e/bugs.json.

    python e2e/make_report.py [--extra "backend: 450 tests passed" ...]
"""
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RESULTS = os.path.join(HERE, ".results", "results.json")
BUGS = os.path.join(HERE, "bugs.json")
OUT = os.path.join(ROOT, "docs", "payroll", "TEST_REPORT.md")
SCREEN = {
    "smoke": "Smoke", "masters": "Masters (components, structures, assignments, periods, slabs, settings, additional salary)",
    "entry": "Payroll entry (bulk run)", "slips": "Salary slips and payslip PDF", "tax": "Income tax (Phase 4)", "roles": "Roles and server-side permissions",
    "visual": "Looks: light/dark, desktop/phone, translations", "exploratory": "Exploratory pass",
    "taxslab": "Income tax slabs", "opening": "Opening balances (go-live)", "proofs": "Tax proofs", "shadow": "Shadow comparison and CTC conversion",
    "accounting": "Accounting: GL mapping, journal, payment, reversal", "bank": "Bank transfer file", "reports": "Payroll reports and exports",
}


def clean(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text or "")


def collect(suite, found):
    for spec in suite.get("specs", []):
        for test in spec["tests"]:
            result = test["results"][-1] if test["results"] else {}
            shots = [a["path"] for a in result.get("attachments", []) if a.get("contentType") == "image/png" and a.get("path")]
            found.append({
                "file": os.path.basename(spec["file"]).replace(".spec.ts", ""), "title": spec["title"], "status": result.get("status", "skipped"),
                "ms": result.get("duration", 0), "error": clean((result.get("error") or {}).get("message", "")).strip().splitlines()[:6],
                "shots": shots, "notes": [a["description"] for a in test.get("annotations", []) if a.get("type") == "observation" and a.get("description")],
            })
    for child in suite.get("suites", []):
        collect(child, found)


def main():
    found = []
    data = json.load(open(RESULTS, encoding="utf-8"))
    for suite in data["suites"]:
        collect(suite, found)
    totals = {key: sum(1 for item in found if item["status"] == key) for key in ("passed", "failed", "skipped", "timedOut")}
    failed = totals["failed"] + totals["timedOut"]
    extras = [sys.argv[i + 1] for i, arg in enumerate(sys.argv) if arg == "--extra" and i + 1 < len(sys.argv)]
    lines = ["# Payroll test report", "", f"Generated {datetime.now():%Y-%m-%d %H:%M} from `frontend/e2e/.results/results.json`. Fictional data only.", "",
             "## Totals", "", "| Suite | Run | Passed | Failed | Skipped |", "|---|---|---|---|---|",
             f"| Browser (Playwright, human-style) | {len(found)} | {totals['passed']} | {failed} | {totals['skipped']} |"]
    lines += [f"| {item.split(':', 1)[0]} | {item.split(':', 1)[1].strip()} | | | |" for item in extras]
    lines += ["", "How it runs: see `docs/payroll/E2E_README.md`. Each browser test signs in as a real role, uses the screen like a person, and then checks the "
              "database (and the server's answer for blocked actions). Expected figures come from `frontend/e2e/expected.ts` (worked out by hand, not read from the engine).", ""]
    for key in SCREEN:
        rows = [item for item in found if item["file"] == key]
        if not rows:
            continue
        lines += [f"## {SCREEN[key]}", "", f"Steps for each case are in `frontend/e2e/{key}.spec.ts`.", "", "| Test case (what should happen) | Result | Actual | Time | Screenshot |", "|---|---|---|---|---|"]
        for item in rows:
            result = "PASS" if item["status"] == "passed" else "SKIPPED" if item["status"] == "skipped" else "FAIL"
            actual = "as expected" if result == "PASS" else "; ".join(line.strip() for line in item["error"][:2]).replace("|", "/")[:220]
            shot = ", ".join(os.path.relpath(p, ROOT).replace("\\", "/") for p in item["shots"]) or ("-" if result == "PASS" else "")
            lines.append(f"| {item['title'].replace('|', '/')} | {result} | {actual} | {item['ms'] / 1000:.1f}s | {shot} |")
        lines.append("")
    notes = [(item["title"], note) for item in found for note in item["notes"]]
    if notes:
        lines += ["## Exploratory observations", ""] + [f"- **{title}**: {note}" for title, note in notes] + [""]
    shots = sorted(f for f in os.listdir(os.path.join(HERE, ".results", "shots"))) if os.path.isdir(os.path.join(HERE, ".results", "shots")) else []
    if shots:
        lines += ["## Key screens", "", f"{len(shots)} screenshots (every tab, light/dark, desktop/phone) are saved in `frontend/e2e/.results/shots/` (not committed).", ""]
    bugs = json.load(open(BUGS, encoding="utf-8")) if os.path.exists(BUGS) else []
    lines += ["## Bugs found", "", "| # | Severity | Description | Steps to reproduce | Fixed |", "|---|---|---|---|---|"]
    for number, bug in enumerate(bugs, 1):
        lines.append(f"| {number} | {bug['severity']} | {bug['description']} | {bug['steps']} | {bug['fixed']} |")
    lines += ["", "## Final state", "", f"{totals['passed']} of {len(found)} browser tests passed, {failed} failed, {totals['skipped']} skipped."]
    open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"report written: {OUT} ({totals['passed']} passed / {failed} failed / {totals['skipped']} skipped)")


main()
