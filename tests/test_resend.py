"""Tests of sending a notification again from the panel."""

import logging
from types import SimpleNamespace

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import CONF_HIDDEN_TEXTS, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import NotificationRecord, OriginKind, Status
from custom_components.notification_journal.store import Query

LOGGED = "logged"
"""A call the Companion app answers by logging a failed push."""
TIMED_OUT = "timed out"
"""A call the Companion app answers by logging that the push server did not answer in time."""


def _phone(hass: HomeAssistant, name: str, *outcomes: str | Exception) -> list[dict]:
    """A notify action whose calls fail one after the other as given, then succeed; returns what it received."""
    received: list[dict] = []

    async def send(call: ServiceCall) -> None:
        received.append(dict(call.data))
        outcome = outcomes[len(received) - 1] if len(received) <= len(outcomes) else None
        if outcome == LOGGED:
            logging.getLogger(MOBILE_APP_LOGGER).error("Error sending notification to %s", name)
        elif outcome == TIMED_OUT:
            logging.getLogger(MOBILE_APP_LOGGER).error("Timeout sending notification to %s", name)
        elif isinstance(outcome, Exception):
            raise outcome

    hass.services.async_register("notify", name, send)
    return received


async def _setup(hass: HomeAssistant, options: dict | None = None) -> RuntimeData:
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, **(options or {})})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _records(hass: HomeAssistant, runtime: RuntimeData) -> list[NotificationRecord]:
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    return (await runtime.store.async_query(Query(newest_first=False))).records


async def _resend(client, record_id: str) -> dict:
    await client.send_json_auto_id({"type": f"{DOMAIN}/resend", "record_id": record_id})
    return await client.receive_json()


async def test_a_failed_notification_is_sent_again_by_hand(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    anna = _phone(hass, "phone_anna", LOGGED)
    runtime = await _setup(hass)
    data = {"message": "Door open", "title": "Door", "data": {"tag": "door"}}
    await hass.services.async_call("notify", "phone_anna", data, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), failed.id)
    first, again = await _records(hass, runtime)

    assert result["success"], result
    assert (first.status, again.status) == (Status.FAILED, Status.SENT)
    assert again.resent_from == failed.id
    assert again.origin.kind == OriginKind.USER
    assert anna == [data, data]


async def test_the_error_of_sending_again_hides_secrets(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phone(hass, "phone_anna", LOGGED, HomeAssistantError("No answer from hook-4711"))
    runtime = await _setup(hass, {CONF_HIDDEN_TEXTS: ["hook-4711"]})
    await hass.services.async_call("notify", "phone_anna", {"message": "Door open"}, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), failed.id)
    _, again = await _records(hass, runtime)

    assert result["error"]["message"] == "No answer from ••••"
    assert again.error == "No answer from hook-4711"


async def test_only_the_failed_members_of_a_group_get_it_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    anna = _phone(hass, "phone_anna", LOGGED)
    ben = _phone(hass, "phone_ben")
    member = {"action": "phone_anna", "data": {"data": {"push": {"sound": "alarm"}}}}
    group = {"platform": "group", "name": "family", "services": [member, {"action": "phone_ben"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [mixed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), mixed.id)
    records = await _records(hass, runtime)

    assert result["success"], result
    assert mixed.status == Status.MIXED
    assert [(r.channel, r.resent_from) for r in records[1:]] == [("notify.phone_anna", mixed.id)]
    assert (len(anna), len(ben)) == (2, 1)
    assert anna[1] == {"message": "Dinner", "data": {"push": {"sound": "alarm"}}}


def _family(*members: str) -> dict:
    return {"platform": "group", "name": "family", "services": [{"action": member} for member in members]}


async def test_a_mixed_group_goes_again_only_to_what_failed_for_sure(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    anna = _phone(hass, "phone_anna", TIMED_OUT)
    ben = _phone(hass, "phone_ben", LOGGED)
    carl = _phone(hass, "phone_carl")
    assert await async_setup_component(hass, "notify", {"notify": [_family("phone_anna", "phone_ben", "phone_carl")]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [mixed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), mixed.id)

    assert result["success"], result
    assert mixed.status == Status.MIXED
    assert (len(anna), len(ben), len(carl)) == (1, 2, 1)


async def test_a_group_that_counts_as_unconfirmed_goes_again_to_what_went_unconfirmed(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    anna = _phone(hass, "phone_anna", TIMED_OUT)
    ben = _phone(hass, "phone_ben")
    assert await async_setup_component(hass, "notify", {"notify": [_family("phone_anna", "phone_ben")]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [unconfirmed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), unconfirmed.id)

    assert result["success"], result
    assert (unconfirmed.status, unconfirmed.counts_as) == (Status.MIXED, Status.UNCONFIRMED)
    assert (len(anna), len(ben)) == (2, 1)


async def test_a_send_again_that_raises_fails_its_notification(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phone(hass, "flaky", LOGGED, HomeAssistantError("Push server unreachable"))
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "flaky", {"message": "Door open"}, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), failed.id)
    _, again = await _records(hass, runtime)

    assert result["error"]["message"] == "Push server unreachable"
    assert (again.status, again.error, again.resent_from) == (Status.FAILED, "Push server unreachable", failed.id)


async def test_a_send_again_that_times_out_leaves_its_notification_unconfirmed(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phone(hass, "flaky", LOGGED, HomeAssistantError("Timeout sending notification to flaky"))
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"flaky": "webhook-flaky"})
    )
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "flaky", {"message": "Door open"}, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), failed.id)
    _, again = await _records(hass, runtime)

    assert result["success"], result
    assert (again.status, again.unconfirmed) == (Status.UNCONFIRMED, True)


async def test_a_send_again_that_times_out_elsewhere_fails_its_notification(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phone(hass, "bridge", LOGGED, HomeAssistantError("Timeout sending notification to bridge"))
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "bridge", {"message": "Door open"}, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), failed.id)
    _, again = await _records(hass, runtime)

    assert not result["success"]
    assert (again.status, again.unconfirmed) == (Status.FAILED, False)


async def test_a_sent_notification_is_sent_again_as_it_was(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    ben = _phone(hass, "phone_ben")
    runtime = await _setup(hass)
    data = {"message": "Fine", "data": {"tag": "fine"}}
    await hass.services.async_call("notify", "phone_ben", data, blocking=True)
    [fine] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), fine.id)
    first, again = await _records(hass, runtime)

    assert result["success"], result
    assert (first.status, again.status, again.resent_from) == (Status.SENT, Status.SENT, fine.id)
    assert ben == [data, data]


async def test_only_a_notify_notification_is_sent_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    runtime = await _setup(hass)
    await hass.services.async_call("persistent_notification", "create", {"message": "Update available"}, blocking=True)
    [bell] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), bell.id)

    assert result["error"]["code"] == "not_supported"
    assert await _records(hass, runtime) == [bell]


async def test_a_command_that_went_out_is_not_sent_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    ben = _phone(hass, "phone_ben")
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "phone_ben", {"message": "clear_notification"}, blocking=True)
    [command] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), command.id)

    assert result["error"]["code"] == "not_supported"
    assert len(ben) == 1


async def test_removed_notify_entities_are_left_out(hass: HomeAssistant, hass_ws_client: WebSocketGenerator) -> None:
    received: list[dict] = []

    async def send_message(call: ServiceCall) -> None:
        received.append(dict(call.data))

    hass.services.async_register("notify", "send_message", send_message)
    for entity in ("notify.kitchen_display", "notify.hall_display"):
        hass.states.async_set(entity, "unknown")
    runtime = await _setup(hass)
    entities = ["notify.kitchen_display", "notify.hall_display"]
    await hass.services.async_call(
        "notify", "send_message", {"message": "Dinner", "entity_id": entities}, blocking=True
    )
    [dinner] = await _records(hass, runtime)
    hass.states.async_remove("notify.hall_display")

    result = await _resend(await hass_ws_client(hass), dinner.id)

    assert result["success"], result
    assert received[1]["entity_id"] == ["notify.kitchen_display"]


async def test_only_administrators_send_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_read_only_access_token: str
) -> None:
    anna = _phone(hass, "phone_anna", LOGGED)
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "phone_anna", {"message": "Door open"}, blocking=True)
    [failed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass, hass_read_only_access_token), failed.id)

    assert result["error"]["code"] == "unauthorized"
    assert len(anna) == 1


async def test_a_replaced_group_with_an_unconfirmed_member_goes_again_to_all(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    anna = _phone(hass, "phone_anna", TIMED_OUT)
    ben = _phone(hass, "phone_ben")
    assert await async_setup_component(hass, "notify", {"notify": [_family("phone_anna", "phone_ben")]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [unconfirmed] = await _records(hass, runtime)
    runtime.store.set_status(unconfirmed.id, Status.REPLACED, unconfirmed.time, None)

    result = await _resend(await hass_ws_client(hass), unconfirmed.id)
    await _records(hass, runtime)

    assert result["success"], result
    assert (len(anna), len(ben)) == (2, 2)


async def test_a_mixed_notify_notify_is_sent_again_only_to_the_failed_phone(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    targets = {"mobile_app_anna": "webhook-anna", "mobile_app_ben": "webhook-ben"}
    for target, webhook in targets.items():
        MockConfigEntry(domain="mobile_app", title=target, data={"webhook_id": webhook}).add_to_hass(hass)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets, _service_name="notify")
    )
    hass.services.async_register(
        "notify",
        "notify",
        lambda call: logging.getLogger(MOBILE_APP_LOGGER).error("Error sending notification to mobile_app_ben"),
    )
    anna, ben = _phone(hass, "mobile_app_anna"), _phone(hass, "mobile_app_ben")
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "notify", {"message": "Door open"}, blocking=True)
    [mixed] = await _records(hass, runtime)

    result = await _resend(await hass_ws_client(hass), mixed.id)

    assert result["success"], result
    assert mixed.status == Status.MIXED
    assert (len(anna), len(ben)) == (0, 1)
