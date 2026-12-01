"""Prints the failed tests of the last Playwright run (title and first lines of the error)."""
import json
import re
import sys

data = json.load(open("e2e/.results/results.json", encoding="utf-8"))
only = sys.argv[1] if len(sys.argv) > 1 else ""


def walk(suite):
    for spec in suite.get("specs", []):
        for test in spec["tests"]:
            for result in test["results"]:
                if result["status"] not in ("passed", "skipped") and only in spec["title"]:
                    message = re.sub(r"\x1b\[[0-9;]*m", "", (result.get("error") or {}).get("message", ""))
                    print("---", spec["title"][:90])
                    print(message[:900])
    for child in suite.get("suites", []):
        walk(child)


for top in data["suites"]:
    walk(top)
