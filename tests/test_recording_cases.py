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
    TAG,
    TIMEOUT,
    async_action,
    async_records,
    async_run_automation,
    async_setup_home,
    async_setup_journal,
    device_name,
    ending,
    recipient_name,
)
from .recording_deviations import (
    CLEAR_IN_MIXED_GROUP,
    EXCLUDE,
    NOTIFY_IN_GROUP,
    PER_DEVICE,
    TAG_LAST,
    TAG_PER_PHONE,
    UNAVAILABLE,
)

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
        failing: dict[str, str | list[str | None]] | None = None,
        deviation: str | None = None,
    ) -> None:
        self.steps = steps
        self.unavailable = unavailable
        self.skipped = list(skipped)
        self.failing = failing or {}
        self.deviation = deviation


def _action(service: str, **data: Any) -> Step:
    return partial(async_action, action=f"notify.{service}", **data)


def _send_message(
    *entity_ids: str, area: str | None = None, exclude: Sequence[str] = (), automation: bool = False
) -> Step:
    """notify.send_message; in an automation for an error a notify entity raises, which only its trace holds."""
    target: dict[str, Any] = {}
    if entity_ids:
        target["entity_id"] = list(entity_ids)
    if area:
        target["area"] = area
    if exclude:
        target["exclude"] = {"entity_id": list(exclude)}
    if automation:

        async def run(hass: HomeAssistant) -> None:
            await async_run_automation(hass, ("notify.send_message", target))

        return run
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
    "`notify.send_message` to `notify.alex_phone` and `notify.sam_phone`": Case(
        _send_message("notify.alex_phone", "notify.sam_phone")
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
    "`notify.send_message` to the area *Downstairs*, the TV unavailable": Case(
        _send_message(area="Downstairs"), unavailable=["notify.tv"], deviation=UNAVAILABLE
    ),
    # Groups
    "`notify.family`": Case(_action("family")),
    "`notify.house`": Case(_action("house")),
    "`notify.notify`": Case(_action("notify")),
    "`notify.notify` with `target` Sam's phone": Case(_action("notify", target=["webhook-sam"])),
    "`notify.everyone`": Case(_action("everyone"), deviation=NOTIFY_IN_GROUP),
    "`notify.send_message` to `notify.displays`": Case(_send_message("notify.displays")),
    "`notify.send_message` to `notify.displays` and `notify.tv`": Case(_send_message("notify.displays", "notify.tv")),
    (
        "`notify.family` with the text *Dinner*, each call a notification of its own"
        " / then `notify.mobile_app_alex` with the same text"
    ): Case(_action("family"), _action("mobile_app_alex")),
    # Skipped channels
    "`notify.family` · Sam's phone": Case(_action("family"), skipped=[SAMS_PHONE]),
    "`notify.family` · both phones": Case(_action("family"), skipped=[ALEXS_PHONE, SAMS_PHONE]),
    "`notify.family` · the group": Case(_action("family"), skipped=["notify.family"]),
    "`notify.house` · Sam's phone, so `notify.kids` reaches no one left": Case(_action("house"), skipped=[SAMS_PHONE]),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv"), skipped=["notify.tv"]
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable · the kitchen display": Case(
        _send_message("notify.kitchen_display", "notify.tv"),
        skipped=["notify.kitchen_display"],
        unavailable=["notify.tv"],
        deviation=UNAVAILABLE,
    ),
    # Failures
    "`notify.mobile_app_sam` · an error": Case(_action("mobile_app_sam"), failing={SAMS_PHONE: FAILED}),
    "`notify.family` · an error for Sam's phone": Case(
        _action("family"), failing={SAMS_PHONE: FAILED}, deviation=PER_DEVICE
    ),
    "`notify.family` · an error for both phones": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: FAILED}
    ),
    "`notify.notify` · an error for Sam's phone": Case(
        _action("notify"), failing={SAMS_PHONE: FAILED}, deviation=PER_DEVICE
    ),
    "`notify.everyone` · an error for Sam's phone": Case(
        _action("everyone"), failing={SAMS_PHONE: FAILED}, deviation=f"{NOTIFY_IN_GROUP}; {PER_DEVICE}"
    ),
    "`notify.house` · an error for Sam's phone through `notify.kids`": Case(
        _action("house"), failing={SAMS_PHONE: [None, FAILED]}, deviation=PER_DEVICE
    ),
    "`notify.family` · a timeout for Sam's phone": Case(
        _action("family"), failing={SAMS_PHONE: TIMEOUT}, deviation=PER_DEVICE
    ),
    "`notify.family` · a timeout for both phones": Case(
        _action("family"), failing={ALEXS_PHONE: TIMEOUT, SAMS_PHONE: TIMEOUT}
    ),
    "`notify.family` · an error for Alex's phone, a timeout for Sam's": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: TIMEOUT}, deviation=PER_DEVICE
    ),
    "`notify.send_message` to `notify.sam_phone` · a timeout": Case(
        _send_message("notify.sam_phone", automation=True), failing={"notify.sam_phone": TIMEOUT}
    ),
    "`notify.send_message` to `notify.alex_phone` and `notify.sam_phone` · a timeout for Sam's phone": Case(
        _send_message("notify.alex_phone", "notify.sam_phone", automation=True),
        failing={"notify.sam_phone": TIMEOUT},
        deviation=PER_DEVICE,
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · an error for the TV": Case(
        _send_message("notify.kitchen_display", "notify.tv", automation=True), failing={"notify.tv": FAILED}
    ),
    "`notify.send_message` to `notify.displays` · an error for the kitchen display": Case(
        _send_message("notify.displays", automation=True),
        failing={"notify.kitchen_display": FAILED},
        deviation=PER_DEVICE,
    ),
    "`notify.send_message` to `notify.displays` · the kitchen display unavailable": Case(
        _send_message("notify.displays"), unavailable=["notify.kitchen_display"], deviation=UNAVAILABLE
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
    "`notify.mobile_app_sam` with *Door open*, `notify.kids` skipped / then `notify.kids` with *Door closed*": Case(
        _action("mobile_app_sam", **OPEN), _action("kids", **CLOSED), skipped=["notify.kids"], deviation=TAG_LAST
    ),
    "`notify.family` with *Door open* / then `notify.family` with *Door closed*, an error for Sam's phone / then"
    " `clear_notification` through `notify.mobile_app_sam`": Case(
        _action("family", **OPEN),
        _action("family", **CLOSED),
        _action("mobile_app_sam", **CLEAR),
        failing={SAMS_PHONE: [None, FAILED]},
        deviation=f"{TAG_PER_PHONE}; {TAG_LAST}",
    ),
    "`notify.family` with *Door open*, an error for Sam's phone / then `notify.family` with *Door closed*": Case(
        _action("family", **OPEN), _action("family", **CLOSED), failing={SAMS_PHONE: [FAILED]}, deviation=TAG_LAST
    ),
    "`notify.family` with *Door open*, a timeout for Sam's phone / then `notify.mobile_app_sam` with"
    " *Door closed*": Case(
        _action("family", **OPEN),
        _action("mobile_app_sam", **CLOSED),
        failing={SAMS_PHONE: [TIMEOUT]},
        deviation=f"{PER_DEVICE}; {TAG_PER_PHONE}",
    ),
    "`notify.staff` with *Door open* / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("staff", **OPEN), _action("mobile_app_alex", **CLOSED), deviation=TAG_PER_PHONE
    ),
    "`notify.family` with *Door open* / then `notify.mobile_app_alex` with *Door closed* / then `clear_notification`"
    " through `notify.mobile_app_sam`": Case(
        _action("family", **OPEN),
        _action("mobile_app_alex", **CLOSED),
        _action("mobile_app_sam", **CLEAR),
        deviation=TAG_PER_PHONE,
    ),
    "`notify.family` with *Door open* / then `clear_notification` through `notify.notify`": Case(
        _action("family", **OPEN), _action("notify", **CLEAR)
    ),
    "`notify.mobile_app_alex` with *Door open* / then `clear_notification` through `notify.mobile_app_alex` / then"
    " `notify.mobile_app_alex` with *Door open*": Case(
        _action("mobile_app_alex", **OPEN), _action("mobile_app_alex", **CLEAR), _action("mobile_app_alex", **OPEN)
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
    calls = ", ".join(sorted(_code(c.channel) + ending(c) for c in record.inner_calls))
    if record.group != record.channel or not calls:
        return f"group {record.group}, calls {calls or NONE}"
    return calls


def _recipients(record: NotificationRecord) -> str:
    """The recipients; without a group, each marked with its state unless it is sent."""
    named = sorted((recipient_name(r), r.kind is not RecipientKind.PERSON) for r in record.recipients)
    marked = [
        (_code(name) if code else name)
        + ("" if record.group or (state := _state(record, name)) == Status.SENT else f" ({state})")
        for name, code in named
    ]
    return ", ".join(marked) or NONE


def _state(record: NotificationRecord, name: str) -> str:
    """A recipient's state: how its calls under the group ended, a device reached twice showing it when one of them
    arrived; the card's status for a call that shows no ending, unless the card is mixed, and without calls."""
    endings = {ending(c).strip(" ()") or Status.SENT for c in record.inner_calls if device_name(c.channel) == name}
    if Status.SENT in endings or not endings:
        return record.status if record.status != Status.PARTIAL else Status.SENT
    return Status.UNCONFIRMED if Status.UNCONFIRMED in endings else Status.FAILED


def _by_recipient(record: NotificationRecord) -> str:
    """The state of each recipient, as the tag tables write it; recipients in the same state together."""
    together: dict[str, list[str]] = {}
    for r in sorted(record.recipients, key=recipient_name):
        name = recipient_name(r)
        together.setdefault(_panel(_state(record, name)), []).append(
            name if r.kind is RecipientKind.PERSON else _code(name)
        )
    return ", ".join(f"{', '.join(names)}: {state}" for state, names in together.items())


def _recorded(records: list[NotificationRecord], tags: bool) -> list[tuple[str, ...]]:
    """What the records hold, as the example tables write it: the card's cells, or for the tag examples the status
    for each recipient."""
    if tags:
        return [(_by_recipient(r),) for r in records]
    return [(_code(r.channel), _under_group(r), _recipients(r), _panel(r.status)) for r in records]


def _panel(status: str) -> str:
    """A status as the panel shows it."""
    return f"*{PANEL_TEXTS[f'status_{status}']}*"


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
