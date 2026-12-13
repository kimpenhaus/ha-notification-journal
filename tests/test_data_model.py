"""The data model drawn in docs/development/database.md has a card for every table of a new database and every class
of a record, and each card names exactly the columns or fields of its own, so a change to either draws it again."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any, get_args, get_type_hints

import pytest

from custom_components.notification_journal.models import NotificationRecord
from custom_components.notification_journal.store import SCHEMA

DRAWING = Path(__file__).resolve().parent.parent / "scripts" / "screenshots" / "data-model.html"
CARD = re.compile(r'<div class="card[^"]*" id="([^"]+)"[^>]*>\s*<header>([^<]+)(.*?)(?=<div class="card|<script)', re.S)
WIRES = re.compile(r'<script type="application/json">(.*?)</script>', re.S)


def _names(text: str) -> set[str]:
    return set(text.split(" · "))


def _view(view: str) -> tuple[list[tuple[str, str, set[str]]], list[list[Any]]]:
    """The cards of a view (id, title, the names its rows draw) and its lines."""
    template = re.search(rf'<template data-view="{view}">(.*?)</template>', DRAWING.read_text(encoding="utf-8"), re.S)
    assert template, f"data-model.html has no view {view}"
    wires = WIRES.search(template[1])
    assert wires, f"the view {view} has no lines"
    cards = [
        (card, title.strip(), set().union(*map(_names, re.findall(r"<code>(.*?)</code>", body))))
        for card, title, body in CARD.findall(template[1])
    ]
    return cards, json.loads(wires[1])


def _cards(view: str, *, labels: bool) -> dict[str, set[str]]:
    """The names each card of a view draws, by its title, which is the card's alone: those of its rows, and with
    `labels` those of the lines that start at it."""
    cards, lines = _view(view)
    titles = [title for _, title, _ in cards]
    assert len(titles) == len(set(titles)), f"the view {view} has cards of the same title"
    return {
        title: names.union(*(_names(line[6]) for line in lines if labels and line[0] == card))
        for card, title, names in cards
    }


def _held(hint: Any) -> list[type]:
    """The dataclasses a type holds, also in lists, optional or nested deeper."""
    if is_dataclass(hint) and isinstance(hint, type):
        return [hint]
    return [cls for arg in get_args(hint) for cls in _held(arg)]


def _classes(model: type) -> list[type]:
    """The class and every dataclass its fields hold."""
    found = [model]
    for hint in get_type_hints(model).values():
        for inner in _held(hint):
            found += [cls for cls in _classes(inner) if cls not in found]
    return found


RECORD = {model.__name__: model for model in _classes(NotificationRecord)}


def test_every_table_is_drawn_with_its_columns() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        # FTS5 keeps its index in shadow tables of its own.
        columns = {
            table: {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            for (table,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'notifications\\_fts\\_%' ESCAPE '\\'"
            )
        }
    # The search's rowid is no column of its own, but drawn as the link to its notification.
    columns["notifications_fts"].add("rowid")

    assert _cards("tables", labels=False) == columns


def test_every_class_of_a_record_has_a_card() -> None:
    assert sorted(_cards("record", labels=True)) == sorted(RECORD)


@pytest.mark.parametrize("model", RECORD.values(), ids=lambda model: model.__name__)
def test_every_class_of_a_record_is_drawn_with_its_fields(model: type) -> None:
    assert _cards("record", labels=True)[model.__name__] == {field.name for field in fields(model)}


def test_every_line_of_a_record_ends_at_the_class_its_field_holds() -> None:
    cards, lines = _view("record")
    titles = {card: title for card, title, _ in cards}

    assert [
        f"{titles[line[0]]}.{name} → {titles[line[3]]}"
        for line in lines
        for name in _names(line[6])
        if [cls.__name__ for cls in _held(get_type_hints(RECORD[titles[line[0]]])[name])] != [titles[line[3]]]
    ] == []


@pytest.mark.parametrize("view", re.findall(r'<template data-view="(\w+)">', DRAWING.read_text(encoding="utf-8")))
def test_every_line_joins_cards_of_its_view(view: str) -> None:
    cards, lines = _view(view)
    ids = {card for card, _, _ in cards}

    assert [line for line in lines if line[0] not in ids or line[3] not in ids] == []


def test_the_example_draws_only_what_its_classes_hold() -> None:
    cards, _ = _view("example")

    assert [
        f"{card}.{name}"
        for card, title, names in cards
        for name in names
        if name not in {field.name for field in fields(RECORD[title])}
        and not isinstance(vars(RECORD[title]).get(name), property)
    ] == []
