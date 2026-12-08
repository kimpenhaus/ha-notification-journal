"""Runs every example of docs/how-it-records.md, checking each of its rows; how they are kept: AGENTS.md."""

import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.notification_journal.const import CONF_EXCLUDED_CHANNELS, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import Call, NotificationRecord, RecipientKind
from custom_components.notification_journal.store import Query

ROOT = Path(__file__).parent.parent
DOC = ROOT / "docs" / "how-it-records.md"
NONE = "\N{EN DASH}"
NOT_RECORDED = "not recorded"
DESCRIBING = ("Reaches", "Alex's phone shows", "Sam's phone shows")
CARD = ("Channel", "Under the group", "Recipients", "Status")
NOTIFICATIONS = ("First notification", "Second notification")
PANEL_TEXTS = json.loads((ROOT / "frontend" / "src" / "translations" / "en.json").read_text(encoding="utf-8"))
PHONES = {"alex": "Alex's phone", "sam": "Sam's phone"}
GROUPS = {
    "family": ["mobile_app_alex", "mobile_app_sam"],
    "kids": ["mobile_app_sam"],
    "house": ["family", "kids"],
    "everyone": ["notify"],
}
DISPLAYS = ["notify.kitchen_display", "notify.hall_display"]
DOWNSTAIRS = [*DISPLAYS, "notify.tv"]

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


async def _world(hass: HomeAssistant, case: Case) -> None:
    """Alex and Sam, each with a phone with the Companion app; the app's own notify.notify; notify groups over the
    phones; three notify entities in the area Downstairs and a group entity over two of them; as the case says."""
    failing = case.failing
    targets = {}
    for name, title in PHONES.items():
        user = await hass.auth.async_create_user(name.title())
        hass.states.async_set(f"person.{name}", "home", {"user_id": user.id, "friendly_name": name.title()})
        MockConfigEntry(
            domain="mobile_app", title=title, data={"webhook_id": f"webhook-{name}", "user_id": user.id}
        ).add_to_hass(hass)
        targets[f"mobile_app_{name}"] = f"webhook-{name}"
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets, _service_name="notify")
    )

    def phone(*names: str) -> Callable[[ServiceCall], None]:
        def send(call: ServiceCall) -> None:
            target = call.data.get("target")
            for name in names:
                if name in failing and (not target or f"webhook-{name}" in target):
                    logging.getLogger(MOBILE_APP_LOGGER).error(failing[name].format(PHONES[name]))

        return send

    for name in PHONES:
        hass.services.async_register("notify", f"mobile_app_{name}", phone(name))
    hass.services.async_register("notify", "notify", phone(*PHONES))
    groups = [
        {"platform": "group", "name": group, "services": [{"action": member} for member in members]}
        for group, members in GROUPS.items()
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    downstairs = ar.async_get(hass).async_create("Downstairs")
    registry = er.async_get(hass)
    for entity_id in DOWNSTAIRS:
        object_id = entity_id.removeprefix("notify.")
        registry.async_get_or_create("notify", "test", object_id, suggested_object_id=object_id)
        registry.async_update_entity(entity_id, area_id=downstairs.id)
        hass.states.async_set(entity_id, "unknown")
    hass.states.async_set("notify.displays", "unknown", {"entity_id": DISPLAYS})
    for entity_id in case.unavailable:
        hass.states.async_set(entity_id, "unavailable")
    await hass.async_block_till_done()


def _action(service: str, message: str = "Dinner", **data: Any) -> Step:
    async def run(hass: HomeAssistant) -> None:
        await hass.services.async_call("notify", service, {"message": message, **data}, blocking=True)
        await hass.async_block_till_done()

    return run


def _send_message(*entity_ids: str, area: str | None = None, exclude: Sequence[str] = ()) -> Step:
    """notify.send_message to the notify entities and the area given, without those in `exclude`. Home Assistant
    announces the call with its target as given; a group entity among the entities called then calls send_message
    for its members (its `entity_id` attribute) in the same context."""

    async def run(hass: HomeAssistant) -> None:
        target: dict[str, Any] = {}
        if entity_ids:
            target["entity_id"] = list(entity_ids)
        if area:
            target["area_id"] = ar.async_get(hass).async_get_area_by_name(area).id
        if exclude:
            target["exclude"] = {"entity_id": list(exclude)}
        calls = [target]
        for entity_id in entity_ids:
            if members := hass.states.get(entity_id).attributes.get("entity_id"):
                calls.append({"entity_id": list(members)})
        context = Context()
        for data in calls:
            hass.bus.async_fire(
                EVENT_CALL_SERVICE,
                {"domain": "notify", "service": "send_message", "service_data": {**data, "message": "Dinner"}},
                context=context,
            )
        await hass.async_block_till_done()

    return run


FAILED = "Error sending notification to {}"
TIMEOUT = "Timeout sending notification to {}"
TAG = {"data": {"tag": "door"}}
SAMS_PHONE = "notify.mobile_app_sam"
EXCLUDE = "issue #230, decision 1 (fix): leave out what an exclude block excludes"
UNAVAILABLE = "issue #230, decision 4 (fix): leave out a target that is unavailable"
NOTIFY_IN_GROUP = "issue #230, decision 7 (fix): resolve notify.notify under a group into its phones"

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
    "`notify.family` · both phones": Case(_action("family"), skipped=["notify.mobile_app_alex", SAMS_PHONE]),
    "`notify.family` · the group": Case(_action("family"), skipped=["notify.family"]),
    "`notify.house` · Sam's phone, so `notify.kids` reaches no one left": Case(_action("house"), skipped=[SAMS_PHONE]),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv"), skipped=["notify.tv"]
    ),
    # Failures
    "`notify.mobile_app_sam` · an error": Case(_action("mobile_app_sam"), failing={"sam": FAILED}),
    "`notify.family` · an error for Sam's phone": Case(_action("family"), failing={"sam": FAILED}),
    "`notify.family` · an error for both phones": Case(_action("family"), failing={"alex": FAILED, "sam": FAILED}),
    "`notify.notify` · an error for Sam's phone": Case(_action("notify"), failing={"sam": FAILED}),
    "`notify.everyone` · an error for Sam's phone": Case(
        _action("everyone"), failing={"sam": FAILED}, deviation=NOTIFY_IN_GROUP
    ),
    "`notify.family` · a timeout for Sam's phone": Case(_action("family"), failing={"sam": TIMEOUT}),
    "`notify.family` · an error for Alex's phone, a timeout for Sam's": Case(
        _action("family"), failing={"alex": FAILED, "sam": TIMEOUT}
    ),
    # Tags
    "`notify.family` with *Door open* / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("family", **OPEN), _action("mobile_app_alex", **CLOSED)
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
    "`clear_notification` through `notify.family`, nothing sent before": Case(_action("family", **CLEAR)),
}


def _code(text: str) -> str:
    return f"`{text}`"


def _under_group(record: NotificationRecord) -> str:
    """The calls under the record's group; a record without a group has none, and a group is its channel. A record
    that breaks this shows its group and calls, which no table writes, so that the example fails."""

    def call(c: Call) -> str:
        note = " (unconfirmed)" if c.unconfirmed else " (failed)" if c.error else ""
        return _code(c.channel) + note

    if record.group is None and not record.inner_calls:
        return NONE
    calls = ", ".join(call(c) for c in sorted(record.inner_calls, key=lambda c: c.channel))
    if record.group != record.channel or not calls:
        return f"group {record.group}, calls {calls or NONE}"
    return calls


def _recipients(record: NotificationRecord) -> str:
    named = sorted((r.name, False) if r.kind is RecipientKind.PERSON else (r.id, True) for r in record.recipients)
    return ", ".join(_code(name) if code else name for name, code in named) or NONE


def _recorded(records: list[NotificationRecord], tags: bool) -> list[tuple[str, ...]]:
    """What the records hold, as the example tables write it: the card's cells, or for the tag examples only the
    recipients and the status."""
    if tags:
        return [(f"{_recipients(r)}: {_status(r)}",) for r in records]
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
    await _world(hass, case)
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, CONF_EXCLUDED_CHANNELS: case.skipped})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data

    for row, (step, expected) in enumerate(zip(case.steps, documented.after, strict=True), start=1):
        await step(hass)
        await runtime.store.async_flush()
        await hass.async_block_till_done(wait_background_tasks=True)
        await runtime.store.async_flush()
        records = (await runtime.store.async_query(Query(newest_first=False))).records
        assert _recorded(records, documented.tags) == expected, f"after row {row}"
