"""A pytest plugin that writes the test results to the job summary of a GitHub Actions run, in the format of Vitest's
report; without `GITHUB_STEP_SUMMARY` it writes nothing."""

from __future__ import annotations

import os
from collections import Counter

import pytest

OUTCOMES = {
    "failed": "failed",
    "error": "failed",
    "xfailed": "expected",
    "passed": "passed",
    "xpassed": "passed",
    "skipped": "skipped",
}
"""What each outcome pytest reports counts as, the first that a test has in this order deciding."""


def _count(count: int, one: str, more: str) -> str:
    return f"{count} {one if count == 1 else more}"


def _file(nodeid: str) -> str:
    return nodeid.split("::", maxsplit=1)[0]


def _line(counts: Counter[str]) -> str:
    parts = []
    if counts["failed"]:
        parts.append(f"❌ **{_count(counts['failed'], 'failure', 'failures')}**")
    if counts["passed"]:
        parts.append(f"✅ **{_count(counts['passed'], 'pass', 'passes')}**")
    if counts["expected"]:
        parts.append(f"🔵 **{_count(counts['expected'], 'expected failure', 'expected failures')}**")
    return " · ".join([*parts, f"{counts['failed'] + counts['passed'] + counts['expected']} total"])


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if not (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        return
    tests: dict[str, str] = {}
    failed_files: set[str] = set()
    for outcome, counts_as in OUTCOMES.items():
        for report in terminalreporter.stats.get(outcome, []):
            if isinstance(report, pytest.TestReport):
                tests.setdefault(report.nodeid, counts_as)
            elif outcome == "error":
                failed_files.add(_file(report.nodeid))
    failed_files |= {_file(nodeid) for nodeid, outcome in tests.items() if outcome == "failed"}
    ran_files = {_file(nodeid) for nodeid, outcome in tests.items() if outcome != "skipped"}
    by_test = Counter(tests.values())
    summary = (
        "## Pytest Test Report\n\n### Summary\n\n"
        f"- **Test Files**: {_line(Counter(failed=len(failed_files), passed=len(ran_files - failed_files)))}\n"
        f"- **Test Results**: {_line(by_test)}\n"
    )
    if by_test["skipped"]:
        summary += f"- **Other**: {_count(by_test['skipped'], 'skip', 'skips')} · {by_test['skipped']} total\n"
    with open(path, "a", encoding="utf-8") as summary_file:
        summary_file.write(summary)
