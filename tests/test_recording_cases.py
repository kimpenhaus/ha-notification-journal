"""The recording cases of docs/recording-cases.md: each row of its tables is run here and must record what it says."""

import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.notification_journal.const import CONF_EXCLUDED_CHANNELS, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import Call, NotificationRecord
from custom_components.notification_journal.store import Query

DOC = Path(__file__).parent.parent / "docs" / "recording-cases.md"
ROW = re.compile(r"^\|\s*([A-Z]\d+)\s*\|")
HEADER = re.compile(r"^\|\s*(Case\s*\||-)")
NONE = "\N{EN DASH}"
PHONES = {"anna": "Anna's phone", "ben": "Ben's phone"}
GROUPS = {
    "family": ["mobile_app_anna", "mobile_app_ben"],
    "kids": ["mobile_app_ben"],
    "house": ["family", "kids"],
    "everyone": ["notify"],
}
DISPLAYS = ["notify.kitchen_display", "notify.hall_display"]

Step = Callable[[HomeAssistant], Awaitable[None]]


def _rows() -> tuple[list[tuple[str, tuple[str, ...]]], list[str]]:
    """The rows of the tables, each the case's ID and what it records (its description left out), and the table
    lines that are neither such a row nor a header."""
    rows, unread = [], []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if (row := ROW.match(line)) is not None:
            cells = [cell.strip().replace("`", "") for cell in line.strip().strip("|").split("|")]
            rows.append((row[1], tuple(cells[2:])))
        elif line.startswith("|") and not HEADER.match(line):
            unread.append(line)
    return rows, unread


ROWS, UNREAD = _rows()
DOCUMENTED = dict(ROWS)


class Case:
    """The calls made one after the other, the actions and entities excluded, and the phones that fail with the
    error they log."""

    def __init__(self, *steps: Step, excluded: Sequence[str] = (), failing: dict[str, str] | None = None) -> None:
        self.steps = steps
        self.excluded = list(excluded)
        self.failing = failing or {}


async def _world(hass: HomeAssistant, failing: dict[str, str]) -> None:
    """Anna and Ben, each with a phone with the Companion app; the app's own notify.notify; legacy groups over the
    phones; three notify entities and a group entity over two of them. A phone in `failing` logs that error."""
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
    for entity in (*DISPLAYS, "notify.tv"):
        hass.states.async_set(entity, "unknown")
    hass.states.async_set("notify.displays", "unknown", {"entity_id": DISPLAYS})
    await hass.async_block_till_done()


def _action(service: str, message: str = "Dinner", **data: object) -> Step:
    async def run(hass: HomeAssistant) -> None:
        await hass.services.async_call("notify", service, {"message": message, **data}, blocking=True)
        await hass.async_block_till_done()

    return run


def _entities(*entity_ids: str) -> Step:
    """notify.send_message to notify entities; a group entity among them calls send_message for its members (its
    `entity_id` attribute) in the same context, as Home Assistant's does."""

    async def run(hass: HomeAssistant) -> None:
        context = Context()
        calls = [list(entity_ids)]
        for entity_id in entity_ids:
            if members := hass.states.get(entity_id).attributes.get("entity_id"):
                calls.append(list(members))
        for targets in calls:
            data = {"entity_id": targets, "message": "Dinner"}
            hass.bus.async_fire(
                EVENT_CALL_SERVICE,
                {"domain": "notify", "service": "send_message", "service_data": data},
                context=context,
            )
        await hass.async_block_till_done()

    return run


FAILED = "Error sending notification to {}"
TIMEOUT = "Timeout sending notification to {}"
TAG = {"data": {"tag": "door"}}

CASES = {
    "N1": Case(_action("mobile_app_anna")),
    "N2": Case(_entities("notify.tv")),
    "N3": Case(_entities("notify.kitchen_display", "notify.tv")),
    "N4": Case(_action("family")),
    "N5": Case(_action("house")),
    "N6": Case(_entities("notify.displays")),
    "N7": Case(_entities("notify.displays", "notify.tv")),
    "N8": Case(_action("notify")),
    "N9": Case(_action("notify", target=["webhook-ben"])),
    "N10": Case(_action("everyone")),
    "N11": Case(_action("family"), _action("mobile_app_anna")),
    "X1": Case(_action("family"), excluded=["notify.mobile_app_ben"]),
    "X2": Case(_action("family"), excluded=["notify.mobile_app_anna", "notify.mobile_app_ben"]),
    "X3": Case(_action("family"), excluded=["notify.family"]),
    "X4": Case(_action("notify"), excluded=["notify.mobile_app_ben"]),
    "X5": Case(_action("notify"), excluded=["notify.mobile_app_anna", "notify.mobile_app_ben"]),
    "X6": Case(_entities("notify.displays"), excluded=["notify.hall_display"]),
    "X7": Case(_entities("notify.kitchen_display", "notify.tv"), excluded=["notify.tv"]),
    "X8": Case(_action("house"), excluded=["notify.kids"]),
    "X9": Case(_action("house"), excluded=["notify.mobile_app_ben"]),
    "X10": Case(_action("notify"), excluded=["notify.notify"]),
    "X11": Case(_entities("notify.displays"), excluded=DISPLAYS),
    "X12": Case(_entities("notify.displays", "notify.tv"), excluded=["notify.hall_display"]),
    "F1": Case(_action("mobile_app_ben"), failing={"ben": FAILED}),
    "F2": Case(_action("family"), failing={"ben": FAILED}),
    "F3": Case(_action("family"), failing={"anna": FAILED, "ben": FAILED}),
    "F4": Case(_action("notify"), failing={"ben": FAILED}),
    "F5": Case(_action("family"), failing={"ben": TIMEOUT}),
    "F6": Case(_action("family"), failing={"anna": FAILED, "ben": TIMEOUT}),
    "T1": Case(_action("family", **TAG), _action("mobile_app_anna", **TAG)),
    "T2": Case(_action("family", **TAG), _action("family", **TAG)),
    "T3": Case(_action("notify", **TAG), _action("family", **TAG)),
    "T4": Case(_action("family", **TAG), _action("notify", message="clear_notification", **TAG)),
    "T5": Case(_action("family", message="clear_notification", **TAG)),
}


def _calls(calls: list[Call]) -> str:
    def call(c: Call) -> str:
        if c.unconfirmed:
            return f"{c.channel} (unconfirmed)"
        if c.error:
            return f"{c.channel} (failed)"
        return c.channel

    return ", ".join(sorted(call(c) for c in calls)) or NONE


def _recorded(records: list[NotificationRecord]) -> tuple[str, ...]:
    """What the records hold, as the table's columns: their number, and for each status, channel, group, member
    calls and recipients, records separated by a slash."""

    def each(value: Callable[[NotificationRecord], str]) -> str:
        return " / ".join(value(record) for record in records) or NONE

    return (
        str(len(records)),
        each(lambda r: r.status.value),
        each(lambda r: r.channel),
        each(lambda r: r.group or NONE),
        each(lambda r: _calls(r.inner_calls)),
        each(lambda r: ", ".join(sorted(x.id for x in r.recipients)) or NONE),
    )


def test_every_documented_case_is_run_and_every_case_documented() -> None:
    assert UNREAD == []
    assert len(ROWS) == len(DOCUMENTED), "a case is in the tables twice"
    assert sorted(DOCUMENTED) == sorted(CASES)


@pytest.mark.parametrize("case", sorted(CASES))
async def test_the_case_records_what_the_table_says(hass: HomeAssistant, case: str) -> None:
    run = CASES[case]
    await _world(hass, run.failing)
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, CONF_EXCLUDED_CHANNELS: run.excluded})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data

    for step in run.steps:
        await step(hass)
    await runtime.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)
    await runtime.store.async_flush()
    records = (await runtime.store.async_query(Query(newest_first=False))).records

    assert _recorded(records) == DOCUMENTED.get(case)
