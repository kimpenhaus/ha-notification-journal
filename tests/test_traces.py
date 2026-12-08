"""Tests of failing a notification whose action raised inside an automation or script."""

from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.models import NotificationRecord, Status
from custom_components.notification_journal.store import Query


@pytest.fixture
def phones(hass: HomeAssistant) -> None:
    """notify.broken raises like an integration that cannot send, notify.phone sends."""

    async def broken(call: ServiceCall) -> None:
        raise HomeAssistantError("Chat not found")

    hass.services.async_register("notify", "broken", broken)
    hass.services.async_register("notify", "phone", lambda call: None)


async def _setup(hass: HomeAssistant) -> RuntimeData:
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _records(hass: HomeAssistant, runtime: RuntimeData) -> dict[str, NotificationRecord]:
    await runtime.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)
    await runtime.store.async_flush()
    return {record.message: record for record in (await runtime.store.async_query(Query())).records}


def _notify(service: str, message: str, **step) -> dict:
    return {"action": f"notify.{service}", "data": {"message": message}, **step}


async def _run(hass: HomeAssistant, *actions: dict) -> None:
    """Set up an automation with these actions and trigger it."""
    automation = {"id": "door", "alias": "Door", "triggers": {"trigger": "event", "event_type": "go"}}
    assert await async_setup_component(hass, "automation", {"automation": [{**automation, "actions": list(actions)}]})
    hass.bus.async_fire("go")


async def test_a_raising_step_of_an_automation_fails_its_notification(hass: HomeAssistant, phones: None) -> None:
    runtime = await _setup(hass)

    await _run(hass, _notify("phone", "Sent"), _notify("broken", "Lost"))
    records = await _records(hass, runtime)

    assert (records["Lost"].status, records["Lost"].error) == (Status.FAILED, "Chat not found")
    assert records["Sent"].status == Status.SENT


async def test_a_step_that_continues_on_error_fails_its_notification(hass: HomeAssistant, phones: None) -> None:
    runtime = await _setup(hass)
    script = {"sequence": [_notify("broken", "Lost", continue_on_error=True), _notify("phone", "After")]}
    assert await async_setup_component(hass, "script", {"script": {"evening": script}})

    await hass.services.async_call("script", "evening", blocking=True)
    records = await _records(hass, runtime)

    assert records["Lost"].status == Status.FAILED
    assert records["After"].status == Status.SENT


async def test_only_the_notification_with_the_failed_text_fails(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    script = {
        "sequence": [
            _notify("flaky", "First", continue_on_error=True),
            _notify("flaky", "Second", continue_on_error=True),
        ]
    }
    calls: list[str] = []

    async def broken_once(call: ServiceCall) -> None:
        calls.append(call.data["message"])
        if len(calls) == 2:
            raise HomeAssistantError("Chat not found")

    hass.services.async_register("notify", "flaky", broken_once)
    assert await async_setup_component(hass, "script", {"script": {"twice": script}})

    await hass.services.async_call("script", "twice", blocking=True)
    records = await _records(hass, runtime)

    assert (records["First"].status, records["Second"].status) == (Status.SENT, Status.FAILED)


TIMEOUT = "Timeout sending notification to Anna's phone"


def _timing_out(hass: HomeAssistant, service: str) -> None:
    """A notify action that raises the Companion app's push timeout."""

    async def slow(call: ServiceCall) -> None:
        raise HomeAssistantError(TIMEOUT)

    hass.services.async_register("notify", service, slow)


def _companion_entities(hass: HomeAssistant, *entities: str) -> None:
    """notify.anna, the notify entity of a phone with the Companion app, and other notify entities, all of whose
    send_message calls raise the push timeout."""
    _timing_out(hass, "send_message")
    er.async_get(hass).async_get_or_create("notify", "mobile_app", "phone-anna", suggested_object_id="anna")
    for entity in ("notify.anna", *entities):
        hass.states.async_set(entity, "unknown")


def _send_message(message: str, *entities: str) -> dict:
    return {"action": "notify.send_message", "target": {"entity_id": list(entities)}, "data": {"message": message}}


async def test_a_raised_push_timeout_leaves_its_notification_unconfirmed(hass: HomeAssistant) -> None:
    _timing_out(hass, "mobile_app_anna")
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"mobile_app_anna": "webhook-anna"})
    )
    runtime = await _setup(hass)

    await _run(hass, _notify("mobile_app_anna", "Late"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].unconfirmed) == (Status.UNCONFIRMED, True)


async def test_a_push_timeout_raised_by_a_companion_notify_entity_leaves_its_notification_unconfirmed(
    hass: HomeAssistant,
) -> None:
    _companion_entities(hass)
    runtime = await _setup(hass)

    await _run(hass, _send_message("Late", "notify.anna"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].unconfirmed) == (Status.UNCONFIRMED, True)


async def test_a_push_timeout_raised_for_several_targets_fails_its_notification(hass: HomeAssistant) -> None:
    _companion_entities(hass, "notify.kitchen_display")
    runtime = await _setup(hass)

    await _run(hass, _send_message("Late", "notify.anna", "notify.kitchen_display"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].unconfirmed) == (Status.FAILED, False)


async def test_a_timeout_raised_by_another_integration_fails_its_notification(hass: HomeAssistant) -> None:
    _timing_out(hass, "slow")
    runtime = await _setup(hass)

    await _run(hass, _notify("slow", "Late"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].error) == (Status.FAILED, TIMEOUT)
