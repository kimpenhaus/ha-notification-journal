"""Tests of failing a notification whose action raised inside an automation or script."""

import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.models import NotificationRecord, Origin, OriginKind, Status
from custom_components.notification_journal.store import Query
from custom_components.notification_journal.traces import AUTOMATION_LOGGER, RunWatcher

from .home import async_records, async_start_automations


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


async def _run_without_id(
    hass: HomeAssistant, *actions: dict, late: bool = False, start: bool = True, **automation
) -> None:
    """Set up an automation without `id` with these actions and start it (see `async_start_automations`)."""
    await async_start_automations(
        hass, {"alias": "Door", "actions": list(actions), **automation}, late=late, start=start
    )


@pytest.mark.parametrize("late", [False, True], ids=["event", "state"])
async def test_a_raising_step_of_an_automation_without_id_fails_its_notification(
    hass: HomeAssistant, phones: None, late: bool
) -> None:
    runtime = await _setup(hass)

    await _run_without_id(hass, _notify("phone", "Sent"), _notify("broken", "Lost"), late=late)
    records = await _records(hass, runtime)

    assert (records["Lost"].status, records["Lost"].error) == (Status.FAILED, "Chat not found")
    assert records["Sent"].status == Status.SENT
    assert (records["Lost"].origin.entity_id, records["Lost"].origin.trace_key) == ("automation.door", None)


async def test_an_unexpected_error_of_an_automation_without_id_fails_its_notification(hass: HomeAssistant) -> None:
    async def crashing(call: ServiceCall) -> None:
        raise OSError("Connection refused")

    hass.services.async_register("notify", "mail", crashing)
    runtime = await _setup(hass)

    await _run_without_id(hass, _notify("mail", "Lost"))
    records = await _records(hass, runtime)

    assert (records["Lost"].status, records["Lost"].error) == (Status.FAILED, "Connection refused")


async def test_a_raising_step_fails_only_the_notification_of_its_own_run(hass: HomeAssistant, phones: None) -> None:
    runtime = await _setup(hass)
    step = {"action": "notify.{{ trigger.event.data.via }}", "data": {"message": "{{ trigger.event.data.text }}"}}

    await _run_without_id(hass, {"delay": 0}, step, mode="parallel", start=False)
    hass.bus.async_fire("go", {"via": "phone", "text": "Same"})
    hass.bus.async_fire("go", {"via": "broken", "text": "Same"})
    records = await async_records(hass, runtime)

    assert [(r.channel, r.status) for r in records] == [
        ("notify.phone", Status.SENT),
        ("notify.broken", Status.FAILED),
    ]


async def test_a_step_without_id_that_continues_on_error_is_not_seen(hass: HomeAssistant, phones: None) -> None:
    runtime = await _setup(hass)

    await _run_without_id(hass, _notify("broken", "Lost", continue_on_error=True))
    records = await _records(hass, runtime)

    assert records["Lost"].status == Status.SENT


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


async def test_a_push_timeout_raised_for_several_targets_leaves_each_unconfirmed(hass: HomeAssistant) -> None:
    _companion_entities(hass, "notify.kitchen_display")
    runtime = await _setup(hass)

    await _run(hass, _send_message("Late", "notify.anna", "notify.kitchen_display"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].unconfirmed) == (Status.UNCONFIRMED, True)


async def test_a_timeout_raised_by_another_integration_fails_its_notification(hass: HomeAssistant) -> None:
    _timing_out(hass, "slow")
    runtime = await _setup(hass)

    await _run(hass, _notify("slow", "Late"))
    records = await _records(hass, runtime)

    assert (records["Late"].status, records["Late"].error) == (Status.FAILED, TIMEOUT)


async def test_a_failed_step_without_trace_claims_no_notification_sent_after_its_error(hass: HomeAssistant) -> None:
    added: list = []
    failed: list[str] = []
    store = SimpleNamespace(
        on_add=lambda listener: added.append(listener) or (lambda: None),
        mark_failed=lambda record_id, *_args, **_kwargs: failed.append(record_id),
    )
    watcher = RunWatcher(hass, store)
    stop = watcher.start()
    logged = dt_util.utcnow()
    params = {"domain": "notify", "service": "phone", "service_data": {"message": "Lost"}}

    watcher.fail_untraced("run", [(("action/0", 0), {"error": "Down", "result": {"params": params}})], logged)
    added[0](_untraced_record("later", logged + timedelta(seconds=1)))
    added[0](_untraced_record("before", logged))
    stop()

    assert failed == ["before"]


def _untraced_record(record_id: str, time: datetime) -> NotificationRecord:
    return NotificationRecord(
        id=record_id,
        time=time,
        source="notify",
        channel="notify.phone",
        title=None,
        message="Lost",
        data=None,
        recipients=[],
        origin=Origin(kind=OriginKind.AUTOMATION, entity_id="automation.door"),
        context_id="run",
    )


async def test_an_error_reading_an_automations_error_does_not_reach_the_call(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    await _setup(hass)

    with patch("custom_components.notification_journal.traces.run_context_id", side_effect=RuntimeError("unexpected")):
        logging.getLogger(AUTOMATION_LOGGER).error("Error while executing automation automation.door")

    assert f"Could not read what {AUTOMATION_LOGGER} logged" in caplog.text
