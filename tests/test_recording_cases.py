"""Runs every example of docs/how-it-records.md, checking each of its rows; how they are kept: AGENTS.md."""

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from custom_components.notification_journal.models import NotificationRecord, RecipientKind, Status

from .home import (
    FAILED,
    PHONES,
    TAG,
    TIMEOUT,
    async_action,
    async_records,
    async_setup_home,
    async_setup_journal,
    ending,
    person,
    recipient_name,
)
from .recording_deviations import CLEAR_IN_MIXED_GROUP, EXCLUDE, NOTIFY_IN_GROUP, TAG_PER_PHONE, UNAVAILABLE

ROOT = Path(__file__).parent.parent
DOC = ROOT / "docs" / "how-it-records.md"
NONE = "\N{EN DASH}"
NOT_RECORDED = "not recorded"
DESCRIBING = ("Reaches", "Alex's phone shows", "Sam's phone shows")
CARD = ("Channel", "Under the group", "Recipients", "Status")
NOTIFICATIONS = ("First notification", "Second notification")
PANEL_TEXTS = json.loads((ROOT / "frontend" / "src" / "translations" / "en.json").read_text(encoding="utf-8"))
Step = Callable[[HomeAssistant], Awaitable[None]]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


@dataclass
class Example:
    """An example of the page: named by its calls, with what the notifications it records show after each row."""

    name: str
    tags: bool
    after: list[list[tuple[str, ...]]]


def _examples() -> list[Example]:
    """The examples of the page's tables. A table is an example table by its last columns: `CARD`, one row a call
    and its notification, or `NOTIFICATIONS`, one row a call and what every notification of the example shows after
    it. A row starting with `then` is a later call of the example above; the other columns, apart from `DESCRIBING`,
    name the example."""
    examples: list[Example] = []
    columns: list[str] | None = None
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            columns = None
        elif columns is None:
            columns = _cells(line)
            results = CARD if tuple(columns[-len(CARD) :]) == CARD else NOTIFICATIONS
            if tuple(columns[-len(results) :]) != results:
                assert not {*CARD[:3], *NOTIFICATIONS} & {*columns}, f"an example table this test does not read: {line}"
                columns = []
        elif columns and not line.startswith("|-"):
            row = dict(zip(columns, _cells(line), strict=True))
            tags = NOTIFICATIONS[0] in row
            name = " \N{MIDDLE DOT} ".join(
                row[column] for column in columns[: -len(NOTIFICATIONS if tags else CARD)] if column not in DESCRIBING
            )
            if tags:
                shown = [(row[column],) for column in NOTIFICATIONS if row[column] not in (NONE, NOT_RECORDED)]
            else:
                shown = [] if row["Channel"] == NOT_RECORDED else [tuple(row[column] for column in CARD)]
            if name.startswith("then "):
                earlier = examples.pop()
                if not tags:
                    shown = [*earlier.after[-1], *shown]
                examples.append(Example(f"{earlier.name} / {name}", tags, [*earlier.after, shown]))
            else:
                examples.append(Example(name, tags, [shown]))
    return examples


EXAMPLES = _examples()
DOCUMENTED = {example.name: example for example in EXAMPLES}


class Case:
    """The calls made one after the other, one for each row of the example; the notify entities unavailable before,
    the channels skipped, the phones that fail with the error they log, and the decision on issue #230 to fix it when
    the journal does not meet the example yet."""

    def __init__(
        self,
        *steps: Step,
        unavailable: Sequence[str] = (),
        skipped: Sequence[str] = (),
        failing: dict[str, str] | None = None,
        deviation: str | None = None,
    ) -> None:
        self.steps = steps
        self.unavailable = unavailable
        self.skipped = list(skipped)
        self.failing = failing or {}
        self.deviation = deviation


def _action(service: str, **data: Any) -> Step:
    return partial(async_action, action=f"notify.{service}", **data)


def _send_message(*entity_ids: str, area: str | None = None, exclude: Sequence[str] = ()) -> Step:
    target: dict[str, Any] = {}
    if entity_ids:
        target["entity_id"] = list(entity_ids)
    if area:
        target["area"] = area
    if exclude:
        target["exclude"] = {"entity_id": list(exclude)}
    return partial(async_action, action="notify.send_message", **target)


ALEXS_PHONE, SAMS_PHONE = "notify.mobile_app_alex", "notify.mobile_app_sam"

OPEN, CLOSED = {"message": "Door open", **TAG}, {"message": "Door closed", **TAG}
CLEAR = {"message": "clear_notification", **TAG}
CASES = {
    # Recipients
    "`notify.mobile_app_alex`": Case(_action("mobile_app_alex")),
    "`notify.send_message` to `notify.tv`": Case(_send_message("notify.tv")),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv")
    ),
    "`notify.send_message` to the area *Downstairs*, `exclude` `notify.tv`": Case(
        _send_message(area="Downstairs", exclude=["notify.tv"]), deviation=EXCLUDE
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable": Case(
        _send_message("notify.kitchen_display", "notify.tv"), unavailable=["notify.tv"], deviation=UNAVAILABLE
    ),
    "`notify.send_message` to `notify.tv`, the TV unavailable": Case(
        _send_message("notify.tv"), unavailable=["notify.tv"], deviation=UNAVAILABLE
    ),
    # Groups
    "`notify.family`": Case(_action("family")),
    "`notify.house`": Case(_action("house")),
    "`notify.notify`": Case(_action("notify")),
    "`notify.notify` with `target` Sam's phone": Case(_action("notify", target=["webhook-sam"])),
    "`notify.everyone`": Case(_action("everyone"), deviation=NOTIFY_IN_GROUP),
    "`notify.send_message` to `notify.displays`": Case(_send_message("notify.displays")),
    "`notify.send_message` to `notify.displays` and `notify.tv`": Case(_send_message("notify.displays", "notify.tv")),
    "`notify.family` with the text *Dinner* / then `notify.mobile_app_alex` with the same text": Case(
        _action("family"), _action("mobile_app_alex")
    ),
    # Skipped channels
    "`notify.family` · Sam's phone": Case(_action("family"), skipped=[SAMS_PHONE]),
    "`notify.family` · both phones": Case(_action("family"), skipped=[ALEXS_PHONE, SAMS_PHONE]),
    "`notify.family` · the group": Case(_action("family"), skipped=["notify.family"]),
    "`notify.house` · Sam's phone, so `notify.kids` reaches no one left": Case(_action("house"), skipped=[SAMS_PHONE]),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv"), skipped=["notify.tv"]
    ),
    # Failures
    "`notify.mobile_app_sam` · an error": Case(_action("mobile_app_sam"), failing={SAMS_PHONE: FAILED}),
    "`notify.family` · an error for Sam's phone": Case(_action("family"), failing={SAMS_PHONE: FAILED}),
    "`notify.family` · an error for both phones": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: FAILED}
    ),
    "`notify.notify` · an error for Sam's phone": Case(_action("notify"), failing={SAMS_PHONE: FAILED}),
    "`notify.everyone` · an error for Sam's phone": Case(
        _action("everyone"), failing={SAMS_PHONE: FAILED}, deviation=NOTIFY_IN_GROUP
    ),
    "`notify.family` · a timeout for Sam's phone": Case(_action("family"), failing={SAMS_PHONE: TIMEOUT}),
    "`notify.family` · an error for Alex's phone, a timeout for Sam's": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: TIMEOUT}
    ),
    # Tags
    "`notify.family` with *Door open* / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("family", **OPEN), _action("mobile_app_alex", **CLOSED), deviation=TAG_PER_PHONE
    ),
    "`notify.family` with *Door open* / then `notify.family` with *Door closed*": Case(
        _action("family", **OPEN), _action("family", **CLOSED)
    ),
    "`notify.notify` with *Door open* / then `notify.family` with *Door closed*": Case(
        _action("notify", **OPEN), _action("family", **CLOSED)
    ),
    "`notify.family` with *Door open*, Sam's phone skipped / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("family", **OPEN), _action("mobile_app_alex", **CLOSED), skipped=[SAMS_PHONE]
    ),
    "`notify.family` with *Door open* / then `clear_notification` through `notify.notify`": Case(
        _action("family", **OPEN), _action("notify", **CLEAR)
    ),
    "`notify.family` with *Door open* / then `clear_notification` through `notify.staff`": Case(
        _action("family", **OPEN), _action("staff", **CLEAR), deviation=f"{TAG_PER_PHONE}; {CLEAR_IN_MIXED_GROUP}"
    ),
    "`clear_notification` through `notify.family`, nothing sent before": Case(_action("family", **CLEAR)),
}


def _code(text: str) -> str:
    return f"`{text}`"


def _under_group(record: NotificationRecord) -> str:
    """The calls under the record's group; a record without a group has none, and a group is its channel. A record
    that breaks this shows its group and calls, which no table writes, so that the example fails."""

    if record.group is None and not record.inner_calls:
        return NONE
    calls = ", ".join(_code(c.channel) + ending(c) for c in sorted(record.inner_calls, key=lambda c: c.channel))
    if record.group != record.channel or not calls:
        return f"group {record.group}, calls {calls or NONE}"
    return calls


def _recipients(record: NotificationRecord) -> str:
    named = sorted((recipient_name(r), r.kind is not RecipientKind.PERSON) for r in record.recipients)
    return ", ".join(_code(name) if code else name for name, code in named) or NONE


def _by_recipient(record: NotificationRecord) -> str:
    """The status for each recipient, as the tag tables write it: a phone's is that of its call under the group when
    the tag replaced or withdrew it there, any other the card's; recipients with the same status together."""
    ended = {}
    for call in record.inner_calls:
        if call.channel in PHONES and ending(call).strip(" ()") in (Status.REPLACED, Status.WITHDRAWN):
            ended[person(call.channel).title()] = f"*{PANEL_TEXTS[f'status_{ending(call).strip(" ()")}']}*"
    together: dict[str, list[str]] = {}
    for r in sorted(record.recipients, key=recipient_name):
        name = recipient_name(r)
        together.setdefault(ended.get(name, _status(record)), []).append(
            name if r.kind is RecipientKind.PERSON else _code(name)
        )
    return ", ".join(f"{', '.join(names)}: {status}" for status, names in together.items())


def _recorded(records: list[NotificationRecord], tags: bool) -> list[tuple[str, ...]]:
    """What the records hold, as the example tables write it: the card's cells, or for the tag examples the status
    for each recipient."""
    if tags:
        return [(_by_recipient(r),) for r in records]
    return [(_code(r.channel), _under_group(r), _recipients(r), _status(r)) for r in records]


def _status(record: NotificationRecord) -> str:
    return f"*{PANEL_TEXTS[f'status_{record.status}']}*"


def test_every_example_is_run_and_every_case_documented() -> None:
    assert EXAMPLES, "no example tables found"
    assert len(EXAMPLES) == len(DOCUMENTED), "an example is in the tables twice"
    assert sorted(DOCUMENTED) == sorted(CASES)
    for name, case in CASES.items():
        assert len(case.steps) == len(DOCUMENTED[name].after), f"one call for each row: {name}"


@pytest.mark.parametrize(
    "example",
    [
        pytest.param(example, marks=pytest.mark.xfail(reason=case.deviation, raises=AssertionError, strict=True))
        if case.deviation
        else example
        for example, case in sorted(CASES.items())
    ],
)
async def test_the_example_records_what_the_table_says(hass: HomeAssistant, example: str) -> None:
    case, documented = CASES[example], DOCUMENTED[example]
    await async_setup_home(hass, unavailable=case.unavailable, failing=case.failing)
    runtime = await async_setup_journal(hass, case.skipped)

    for row, (step, expected) in enumerate(zip(case.steps, documented.after, strict=True), start=1):
        await step(hass)
        assert _recorded(await async_records(hass, runtime), documented.tags) == expected, f"after row {row}"
