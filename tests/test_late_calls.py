"""Calls that reach the journal only after they ran: made by an automation started by a state change."""

import asyncio
import logging
from types import SimpleNamespace

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import NotificationRecord, Status
from custom_components.notification_journal.store import Query

FAILED = "Error sending notification to {}"


async def _setup(hass: HomeAssistant) -> RuntimeData:
    assert await async_setup_component(hass, "persistent_notification", {})
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def _phone(hass: HomeAssistant, name: str, device: str, *errors: str) -> None:
    """A Companion app's notify action whose push fails with the errors, logged as the app does after the push."""

    async def send(call: ServiceCall) -> None:
        await asyncio.sleep(0)
        for error in errors:
            logging.getLogger(MOBILE_APP_LOGGER).error(error.format(device))

    hass.services.async_register("notify", name, send)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={name: f"webhook-{name}"})
    )
    MockConfigEntry(domain="mobile_app", title=device, data={"webhook_id": f"webhook-{name}"}).add_to_hass(hass)


async def _family(hass: HomeAssistant) -> None:
    group = {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}, {"action": "phone_ben"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()


async def _on_low_level(hass: HomeAssistant, runtime: RuntimeData, *actions: dict) -> list[NotificationRecord]:
    """Run the actions from an automation started by input_number.level falling below 20, set by another one."""
    assert await async_setup_component(
        hass, "input_number", {"input_number": {"level": {"min": 0, "max": 100, "initial": 50}}}
    )
    automations = [
        {
            "id": "refresh",
            "alias": "Refresh",
            "triggers": {"trigger": "event", "event_type": "refresh"},
            "actions": [
                {
                    "action": "input_number.set_value",
                    "target": {"entity_id": "input_number.level"},
                    "data": {"value": 10},
                }
            ],
        },
        {
            "id": "low_level",
            "alias": "Low level",
            "triggers": {"trigger": "numeric_state", "entity_id": "input_number.level", "below": 20},
            "actions": list(actions),
        },
    ]
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()
    hass.bus.async_fire("refresh")
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    return (await runtime.store.async_query(Query(limit=100))).records


async def test_group_call_is_one_record_with_inner_calls(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", "Anna's phone")
    _phone(hass, "phone_ben", "Ben's phone")
    await _family(hass)
    runtime = await _setup(hass)

    records = await _on_low_level(hass, runtime, {"action": "notify.family", "data": {"message": "Level low"}})

    assert len(records) == 1, [(r.channel, r.group) for r in records]
    assert sorted(call.channel for call in records[0].inner_calls) == ["notify.phone_anna", "notify.phone_ben"]


async def test_failed_push_fails_the_notification(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", "Anna's phone", FAILED)
    runtime = await _setup(hass)

    (record,) = await _on_low_level(hass, runtime, {"action": "notify.phone_anna", "data": {"message": "Level low"}})

    assert (record.status, record.error) == (Status.FAILED, "Error sending notification to Anna's phone")


async def test_failed_member_fails_the_group_in_part(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", "Anna's phone", FAILED)
    _phone(hass, "phone_ben", "Ben's phone")
    await _family(hass)
    runtime = await _setup(hass)

    (record,) = await _on_low_level(hass, runtime, {"action": "notify.family", "data": {"message": "Level low"}})

    assert record.status == Status.PARTIAL


async def test_bell_dismissed_by_the_automation_names_it(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)

    (record,) = await _on_low_level(
        hass,
        runtime,
        {"action": "persistent_notification.create", "data": {"message": "Level low", "notification_id": "low"}},
        {"action": "persistent_notification.dismiss", "data": {"notification_id": "low"}},
    )

    assert record.origin.entity_id == "automation.low_level"
    assert record.status is Status.DISMISSED
    assert record.status_by is not None and record.status_by.entity_id == "automation.low_level"
