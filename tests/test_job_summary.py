"""Tests of the pytest plugin that writes the test results to the job summary of a GitHub Actions run."""

from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_job_summary


def _test(nodeid: str, outcome: str = "passed", when: str = "call") -> pytest.TestReport:
    return pytest.TestReport(nodeid, (nodeid, 0, nodeid), {}, outcome, None, when)


def _summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stats: dict[str, list]) -> str:
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    pytest_job_summary.pytest_terminal_summary(SimpleNamespace(stats=stats))
    return path.read_text(encoding="utf-8")


def test_counts_files_and_tests_as_vitest_does(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    passed = [
        _test(nodeid)
        for nodeid in ("tests/test_a.py::test_one", "tests/test_a.py::test_two", "tests/test_b.py::test_one")
    ]
    stats = {
        "passed": passed,
        "failed": [_test("tests/test_b.py::test_two", "failed")],
        "xfailed": [_test("tests/test_c.py::test_known", "skipped")],
        "skipped": [_test("tests/test_d.py::test_one", "skipped"), _test("tests/test_d.py::test_two", "skipped")],
    }

    assert _summary(tmp_path, monkeypatch, stats) == (
        "## Pytest Test Report\n\n### Summary\n\n"
        "- **Test Files**: ❌ **1 failure** · ✅ **2 passes** · 3 total\n"
        "- **Test Results**: ❌ **1 failure** · ✅ **3 passes** · 🔵 **1 expected failure** · 5 total\n"
        "- **Other**: 2 skips · 2 total\n"
    )


def test_an_error_in_teardown_fails_the_test_that_passed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stats = {
        "passed": [_test("tests/test_a.py::test_one")],
        "error": [_test("tests/test_a.py::test_one", "failed", "teardown")],
    }

    assert "- **Test Results**: ❌ **1 failure** · 1 total\n" in _summary(tmp_path, monkeypatch, stats)


def test_a_class_that_cannot_be_collected_fails_its_file_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stats = {
        "failed": [_test("tests/test_a.py::TestA::test_one", "failed")],
        "error": [pytest.CollectReport("tests/test_a.py::TestB", "failed", None, [])],
    }

    assert "- **Test Files**: ❌ **1 failure** · 1 total\n" in _summary(tmp_path, monkeypatch, stats)


def test_a_file_that_cannot_be_collected_fails_without_a_test(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stats = {"error": [pytest.CollectReport("tests/test_broken.py", "failed", None, [])]}

    assert _summary(tmp_path, monkeypatch, stats) == (
        "## Pytest Test Report\n\n### Summary\n\n"
        "- **Test Files**: ❌ **1 failure** · 1 total\n"
        "- **Test Results**: 0 total\n"
    )


def test_writes_nothing_outside_github_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(tmp_path)

    pytest_job_summary.pytest_terminal_summary(SimpleNamespace(stats={"passed": [_test("tests/test_a.py::test_one")]}))

    assert not any(tmp_path.iterdir())
    assert capsys.readouterr() == ("", "")
