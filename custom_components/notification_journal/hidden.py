"""Hide secrets in what the panel shows: the values in `secrets.yaml` and the texts the options name.

It keeps them from a passing look, on a screen everyone sees or in an export, and is no access control: whoever may see
a notification gets its texts as they are with `notification_journal/get` and `reveal`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.network import is_ip_address
from homeassistant.util.yaml import load_yaml
from yarl import URL

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

MASK = "••••"
"""Stands for a hidden text, whatever its length."""
REVEALED = ("\ue000", "\ue001")
"""Enclose a hidden text in a revealed record, so the panel knows which part it was."""
MIN_SECRET_LENGTH = 4
"""A shorter value in `secrets.yaml` stays shown, or a port or a number of days would hide every such number."""
WHOLE_WORD = r"(?:(?<![^\W_])|(?<=%[0-9A-Fa-f][0-9A-Fa-f]))(?:{})(?![^\W_])"
"""A text between other characters than letters and digits, also as an address encodes them (`%20`); `_` ends a word, as
it marks emphasis in Markdown."""
IDENTIFIERS = ("tag", "action")
"""Kept in the data: the panel filters by the tag and finds the button an answer chose by its action."""
SWITCHES = ("true", "false", "null")
"""Values written in `secrets.yaml` that are no text."""
SERVER = re.compile(r"https?://[^/@?#\s]+/?", re.IGNORECASE)
"""The address of a server, without a path or a password."""


@dataclass(frozen=True, slots=True)
class HiddenTexts:
    """The texts hidden in the panel."""

    patterns: tuple[re.Pattern[str], ...] = ()

    def hide(self, value: Any, *, reveal: bool = False) -> Any:
        """Return the value with every hidden text in it masked, or with `reveal` enclosed in `REVEALED`, at any depth;
        keys and `IDENTIFIERS` stay."""
        if isinstance(value, dict):
            return {key: item if key in IDENTIFIERS else self.hide(item, reveal=reveal) for key, item in value.items()}
        if isinstance(value, list):
            return [self.hide(item, reveal=reveal) for item in value]
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            return value
        text = str(value)
        # All are looked for in the text as it is, as one masked first could keep another from being found.
        found = sorted(span for pattern in self.patterns for match in pattern.finditer(text) for span in _spans(match))
        if not found:
            return value
        merged = [found[0]]
        for start, stop in found:
            if start > merged[-1][1]:
                merged.append((start, stop))
            else:
                merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
        parts, end = [], 0
        for start, stop in merged:
            parts += [text[end:start], text[start:stop].join(REVEALED) if reveal else MASK]
            end = stop
        return "".join([*parts, text[end:]])


HIDDEN_TEXTS: HassKey[HiddenTexts] = HassKey(f"{DOMAIN}_hidden_texts")
"""The texts the panel hides; they outlast a reload, as an open panel gets changes also while it runs."""


def _spans(match: re.Match[str]) -> list[tuple[int, int]]:
    """Where a found text is hidden: its groups when the expression has some, so `code: (\\d+)` keeps the word."""
    spans = [match.span(index) for index in range(1, match.re.groups + 1)] or [match.span()]
    return [(start, stop) for start, stop in spans if start < stop]


def compile_text(text: str) -> re.Pattern[str]:
    """Return what finds a text of the options, a word or a regular expression; raise ValueError for one that is no
    expression or finds the empty text."""
    try:
        re.compile(text)
        pattern = re.compile(WHOLE_WORD.format(text), re.IGNORECASE)
    except (re.error, OverflowError) as err:
        raise ValueError(str(err)) from err
    if pattern.fullmatch(""):
        raise ValueError("finds the empty text")
    return pattern


def load_hidden_texts(texts: Iterable[str], secrets_file: str | None, own_addresses: Iterable[str]) -> HiddenTexts:
    """Return the texts to hide: those of the options and the values in `secrets_file`, which it reads, if given."""
    texts = list(texts)
    # A plain word is found as written, below.
    patterns = [compile_text(text) for text in texts if re.escape(text) != text]
    if texts:
        # As written too: `pa$$word` is a valid expression that never finds itself.
        patterns.append(_any_of(texts, re.IGNORECASE))
    if secrets_file is not None and (values := _secrets(Path(secrets_file), own_addresses)):
        patterns.append(_any_of(values))
    return HiddenTexts(tuple(patterns))


def _any_of(texts: Iterable[str], flags: re.RegexFlag = re.NOFLAG) -> re.Pattern[str]:
    """What finds each of the texts, also as an address encodes it."""
    # The longest first, so one that holds another is hidden as a whole.
    ordered = sorted(texts, key=lambda text: (-len(text), text))
    found = WHOLE_WORD.format("|".join("".join(map(_character, text)) for text in ordered))
    # Looked ahead for, so one that starts within another is found too.
    return re.compile(f"(?=({found}))", flags)


def _character(character: str) -> str:
    """What finds a character, as it is or encoded: tools differ in which they encode, and in upper or lower case."""
    encoded = quote(character, safe="")
    if encoded == character:
        return re.escape(character)
    return rf"(?:{re.escape(character)}|(?i:{encoded}){r'|\+' if character == ' ' else ''})"


def _secrets(path: Path, own_addresses: Iterable[str]) -> set[str]:
    try:
        content = load_yaml(path)
        # As the file has them too: Home Assistant reads 0471 without quotes as the number 313. Like Home Assistant's
        # loader, the C one takes a tab after the colon.
        written = yaml.load(path.read_text(encoding="utf-8"), getattr(yaml, "CBaseLoader", yaml.BaseLoader))
    except FileNotFoundError:
        return set()
    except (HomeAssistantError, OSError, yaml.YAMLError) as err:
        # Only its type: the text of the error can quote a secret.
        _LOGGER.warning("Could not read %s, so the panel does not hide its values: %s", path, type(err).__name__)
        return set()
    own = {name for url in map(URL, own_addresses) for name in (url.host, url.authority, str(url.port))}
    return {
        text
        for text in {*_texts(content), *_texts(written)}
        if len(text) >= MIN_SECRET_LENGTH and text.lower() not in SWITCHES and text not in own and not _is_server(text)
    }


def _texts(value: Any) -> Iterable[str]:
    """The values at any depth as text."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _texts(item)
    elif isinstance(value, str | int | float):
        yield str(value).strip()


def _is_server(text: str) -> bool:
    """Whether the text only names a server: hiding it would keep the panel from loading the pictures there."""
    return is_ip_address(text) or SERVER.fullmatch(text) is not None
