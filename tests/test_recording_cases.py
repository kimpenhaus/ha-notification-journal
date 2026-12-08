"""The recording cases of docs/recording-cases.md: each row of its tables is run here and must record what it says."""

import logging
import re
from collections.abc import Awaitable, Callable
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
ROW = re.compile(r"^\| ([A-Z]\d+) \|")
NONE = "\N{EN DASH}"
PHONES = {"anna": "Anna's phone", "ben": "Ben's phone"}
GROUPS = {
    "family": ["mobile_app_anna", "mobile_app_ben"],
    "kids": ["mobile_app_ben"],
    "house": ["family", "kids"],
    "everyone": ["notify"],
}

Steps = Callable[[HomeAssistant], Awaitable[None]]


def _documented() -> dict[str, tuple[str, ...]]:
    """The rows of the table: the case's ID and what it records, the case's description left out."""
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if ROW.match(line):
            cells = [cell.strip().replace("`", "") for cell in line.strip("|").split("|")]
            rows[cells[0]] = tuple(cells[2:])
    return rows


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
            reached = [f"webhook-{name}" for name in names]
            wanted = call.data.get("target") or reached
            for name in names:
                if name in failing and f"webhook-{name}" in wanted:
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
    for entity in ("notify.kitchen_display", "notify.hall_display", "notify.tv"):
        hass.states.async_set(entity, "unknown")
    hass.states.async_set(
        "notify.displays", "unknown", {"entity_id": ["notify.kitchen_display", "notify.hall_display"]}
    )
    await hass.async_block_till_done()


def _action(service: str, message: str = "Dinner", **data: object) -> Steps:
    async def run(hass: HomeAssistant) -> None:
        await hass.services.async_call("notify", service, {"message": message, **data}, blocking=True)
        await hass.async_block_till_done()

    return run


def _entities(*entity_ids: str) -> Steps:
    """notify.send_message to notify entities; a group entity calls send_message for its members in the same
    context, as Home Assistant's does."""

    async def run(hass: HomeAssistant) -> None:
        context = Context()
        calls = [list(entity_ids)]
        if "notify.displays" in entity_ids:
            calls.append(["notify.kitchen_display", "notify.hall_display"])
        for targets in calls:
            data = {"entity_id": targets, "message": "Dinner"}
            hass.bus.async_fire(
                EVENT_CALL_SERVICE,
                {"domain": "notify", "service": "send_message", "service_data": data},
                context=context,
            )
        await hass.async_block_till_done()

    return run


def _then(*steps: Steps) -> Steps:
    async def run(hass: HomeAssistant) -> None:
        for step in steps:
            await step(hass)

    return run


FAILED = "Error sending notification to {}"
TIMEOUT = "Timeout sending notification to {}"
TAG = {"data": {"tag": "door"}}

CASES: dict[str, tuple[Steps, dict[str, object], dict[str, str]]] = {
    # ID: (what is sent, options, failing phones)
    "N1": (_action("mobile_app_anna"), {}, {}),
    "N2": (_entities("notify.tv"), {}, {}),
    "N3": (_entities("notify.kitchen_display", "notify.tv"), {}, {}),
    "N4": (_action("family"), {}, {}),
    "N5": (_action("house"), {}, {}),
    "N6": (_entities("notify.displays"), {}, {}),
    "N7": (_entities("notify.displays", "notify.tv"), {}, {}),
    "N8": (_action("notify"), {}, {}),
    "N9": (_action("notify", target=["webhook-ben"]), {}, {}),
    "N10": (_action("everyone"), {}, {}),
    "N11": (_then(_action("family"), _action("mobile_app_anna")), {}, {}),
    "X1": (_action("family"), {CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_ben"]}, {}),
    "X2": (_action("family"), {CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_anna", "notify.mobile_app_ben"]}, {}),
    "X3": (_action("family"), {CONF_EXCLUDED_CHANNELS: ["notify.family"]}, {}),
    "X4": (_action("notify"), {CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_ben"]}, {}),
    "X5": (_action("notify"), {CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_anna", "notify.mobile_app_ben"]}, {}),
    "X6": (_entities("notify.displays"), {CONF_EXCLUDED_CHANNELS: ["notify.hall_display"]}, {}),
    "X7": (_entities("notify.kitchen_display", "notify.tv"), {CONF_EXCLUDED_CHANNELS: ["notify.tv"]}, {}),
    "F1": (_action("mobile_app_ben"), {}, {"ben": FAILED}),
    "F2": (_action("family"), {}, {"ben": FAILED}),
    "F3": (_action("family"), {}, {"anna": FAILED, "ben": FAILED}),
    "F4": (_action("notify"), {}, {"ben": FAILED}),
    "F5": (_action("family"), {}, {"ben": TIMEOUT}),
    "F6": (_action("family"), {}, {"anna": FAILED, "ben": TIMEOUT}),
    "T1": (_then(_action("family", **TAG), _action("mobile_app_anna", **TAG)), {}, {}),
    "T2": (_then(_action("family", **TAG), _action("family", **TAG)), {}, {}),
    "T3": (_then(_action("notify", **TAG), _action("family", **TAG)), {}, {}),
    "T4": (_then(_action("family", **TAG), _action("notify", "clear_notification", **TAG)), {}, {}),
    "T5": (_action("family", "clear_notification", **TAG), {}, {}),
}


def _calls(calls: list[Call]) -> str:
    def call(c: Call) -> str:
        return f"{c.channel} (unconfirmed)" if c.unconfirmed else f"{c.channel} (failed)" if c.error else c.channel

    return ", ".join(sorted(call(c) for c in calls)) or NONE


def _recorded(records: list[NotificationRecord]) -> tuple[str, ...]:
    """What the records hold, as the table's columns: their number, and for each status, group, member calls and
    recipients, records separated by a slash."""

    def each(value: Callable[[NotificationRecord], str]) -> str:
        return " / ".join(value(record) for record in records) or NONE

    return (
        str(len(records)),
        each(lambda r: r.status.value),
        each(lambda r: r.group or NONE),
        each(lambda r: _calls(r.inner_calls)),
        each(lambda r: ", ".join(sorted(x.id for x in r.recipients)) or NONE),
    )


def test_every_documented_case_is_run_and_every_case_documented() -> None:
    assert sorted(_documented()) == sorted(CASES)


@pytest.mark.parametrize("case", sorted(CASES))
async def test_the_case_records_what_the_table_says(hass: HomeAssistant, case: str) -> None:
    steps, options, failing = CASES[case]
    await _world(hass, failing)
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data

    await steps(hass)
    await runtime.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)
    await runtime.store.async_flush()
    records = (await runtime.store.async_query(Query(newest_first=False))).records

    assert _recorded(records) == _documented().get(case)
