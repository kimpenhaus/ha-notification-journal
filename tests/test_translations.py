"""Tests of the translations: English and German are complete, any other language may be partial.

A text a language leaves out is shown in English, by Home Assistant for the integration and by the panel for its own.
An empty one, as Crowdin sends for a text not translated yet, would show as such and is refused.
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
COMPONENT = ROOT / "custom_components" / "notification_journal"
PANEL = ROOT / "frontend" / "src" / "translations"
COMPLETE = ("en", "de")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def flatten(node: object, prefix: str = "") -> dict[str, str]:
    if isinstance(node, dict):
        return {key: text for name, value in node.items() for key, text in flatten(value, f"{prefix}{name}.").items()}
    return {prefix.rstrip("."): node}


def problems(source: dict[str, str], translation: dict[str, str], complete: bool) -> list[str]:
    found = [f"unknown key {key}" for key in translation.keys() - source.keys()]
    if complete:
        found += [f"missing key {key}" for key in source.keys() - translation.keys()]
    for key in translation.keys() & source.keys():
        text = translation[key]
        if not isinstance(text, str):
            found.append(f"{key} is no text")
        elif not text.strip():
            found.append(f"{key} is empty")
        elif set(PLACEHOLDER.findall(text)) != set(PLACEHOLDER.findall(source[key])):
            found.append(f"{key} has other placeholders than {source[key]!r}")
    return sorted(found)


def languages(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.json"))


@pytest.mark.parametrize("path", languages(COMPONENT / "translations"), ids=lambda path: path.stem)
def test_integration_translation(path: Path) -> None:
    strings = flatten(json.loads((COMPONENT / "strings.json").read_text()))
    translation = flatten(json.loads(path.read_text()))
    assert problems(strings, translation, path.stem in COMPLETE) == []


@pytest.mark.parametrize("path", languages(PANEL), ids=lambda path: path.stem)
def test_panel_translation(path: Path) -> None:
    english = json.loads((PANEL / "en.json").read_text())
    assert problems(english, json.loads(path.read_text()), path.stem in COMPLETE) == []


def test_complete_languages_exist_for_both() -> None:
    for language in COMPLETE:
        assert (COMPONENT / "translations" / f"{language}.json").is_file()
        assert (PANEL / f"{language}.json").is_file()


def test_problems_finds_unknown_keys_wrong_placeholders_and_empty_texts() -> None:
    source = {"a": "Send to {count} recipients", "b": "Cancel"}
    assert problems(source, {"a": "An {anzahl} senden", "c": "?"}, complete=False) == [
        "a has other placeholders than 'Send to {count} recipients'",
        "unknown key c",
    ]
    assert problems(source, {"a": "", "b": " "}, complete=False) == ["a is empty", "b is empty"]
    assert problems(source, {"a": "An {count} senden"}, complete=True) == ["missing key b"]
    assert problems(source, {"a": "An {count} senden"}, complete=False) == []
