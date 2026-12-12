"""A pytest plugin that writes the test results to the job summary of a GitHub Actions run, as Vitest's report does.

CI loads it with `-p pytest_job_summary`; without `GITHUB_STEP_SUMMARY` it writes nothing.
"""

from __future__ import annotations

import os
from collections import Counter

import pytest

TITLE = "Pytest Test Report"
OUTCOMES = {"failed": "failed", "error": "failed", "xfailed": "expected", "passed": "passed", "xpassed": "passed"}
"""What each outcome pytest reports counts as, the first that a test has in this order deciding."""


def _count(count: int, one: str, more: str) -> str:
    return f"{count} {one if count == 1 else more}"


def _line(counts: Counter[str], *, expected: bool = False) -> str:
    parts = []
    if counts["failed"]:
        parts.append(f"❌ **{_count(counts['failed'], 'failure', 'failures')}**")
    if counts["passed"]:
        parts.append(f"✅ **{_count(counts['passed'], 'pass', 'passes')}**")
    if expected and counts["expected"]:
        parts.append(f"🔵 **{_count(counts['expected'], 'expected failure', 'expected failures')}**")
    total = counts["failed"] + counts["passed"] + (counts["expected"] if expected else 0)
    return " · ".join([*parts, f"{total} total"])


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Append the counts of test files and tests to the job summary, in the format of Vitest's GitHub Actions
    reporter."""
    if not (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        return
    tests: dict[str, str] = {}
    for outcome in [*OUTCOMES, "skipped"]:
        for report in terminalreporter.stats.get(outcome, []):
            tests.setdefault(report.nodeid, OUTCOMES.get(outcome, "skipped"))
    files: dict[str, str] = {}
    for nodeid, outcome in tests.items():
        file = nodeid.split("::")[0]
        files[file] = "failed" if outcome == "failed" or files.get(file) == "failed" else "passed"
    by_test = Counter(tests.values())
    summary = (
        f"## {TITLE}\n\n### Summary\n\n"
        f"- **Test Files**: {_line(Counter(files.values()))}\n"
        f"- **Test Results**: {_line(by_test, expected=True)}\n"
    )
    if by_test["skipped"]:
        summary += f"- **Other**: {_count(by_test['skipped'], 'skip', 'skips')} · {by_test['skipped']} total\n"
    with open(path, "a", encoding="utf-8") as summary_file:
        summary_file.write(summary)
