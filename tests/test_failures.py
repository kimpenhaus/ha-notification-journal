"""Tests of marking notifications failed from what the Companion app logs while sending them."""

import logging
from contextvars import Context
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_capture_events

from custom_components.notification_journal import RuntimeData, failures
from custom_components.notification_journal.const import DEFAULT_OPTIONS, DOMAIN, EVENT_FAILED, EVENT_UNCONFIRMED
from custom_components.notification_journal.failures import GROUP_LOGGER, MOBILE_APP_LOGGER
from custom_components.notification_journal.models import NotificationRecord, Origin, OriginKind, Status
from custom_components.notification_journal.sources.notify import SentCall
from custom_components.notification_journal.store import Query, TagClose

FAILED = "Error sending notification to {}"
RATE_LIMIT = "Rate limit exceeded sending notification to {}"
TIMEOUT = "Timeout sending notification to {}"
ORIGIN = Origin(kind=OriginKind.UNKNOWN)


def _phone(hass: HomeAssistant, name: str, *errors: str, level: int = logging.ERROR) -> None:
    """A notify action that logs like the Companion app's when its push fails, and succeeds all the same."""

    async def send(call: ServiceCall) -> None:
        for error in errors:
            logging.getLogger(MOBILE_APP_LOGGER).log(level, error.format(name))

    hass.services.async_register("notify", name, send)


async def _setup(hass: HomeAssistant) -> RuntimeData:
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _family(hass: HomeAssistant, *, nested: bool = False) -> None:
    def group(name: str, *members: str) -> dict:
        return {"platform": "group", "name": name, "services": [{"action": member} for member in members]}

    groups = (
        [group("family", "phone_anna", "kids"), group("kids", "phone_ben")]
        if nested
        else [group("family", "phone_anna", "phone_ben")]
    )
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()


async def _send(hass: HomeAssistant, runtime: RuntimeData, service: str) -> NotificationRecord:
    await hass.services.async_call("notify", service, {"message": "Dinner"}, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    records = (await runtime.store.async_query(Query())).records
    assert len(records) == 1, records
    return records[0]


async def test_a_logged_push_error_fails_the_notification(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", FAILED)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "phone_anna")

    assert (record.status, record.error) == (Status.FAILED, "Error sending notification to phone_anna")


async def test_a_rate_limit_fails_the_notification(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", RATE_LIMIT, level=logging.WARNING)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "phone_anna")

    assert record.status == Status.FAILED


async def test_one_failed_member_makes_the_group_mixed(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", FAILED)
    _phone(hass, "phone_ben")
    await _family(hass)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "family")

    assert (record.status, record.error) == (Status.MIXED, None)
    errors = {call.channel: call.error for call in record.inner_calls}
    assert errors == {"notify.phone_anna": "Error sending notification to phone_anna", "notify.phone_ben": None}


async def test_every_failed_member_fails_the_group(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", FAILED)
    _phone(hass, "phone_ben", FAILED)
    await _family(hass)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "family")

    assert record.status == Status.FAILED
    assert all(call.error for call in record.inner_calls)


async def test_other_log_lines_leave_notifications_alone(hass: HomeAssistant) -> None:
    async def noisy(call: ServiceCall) -> None:
        logging.getLogger("homeassistant.components.other").error("Unrelated")
        logging.getLogger(MOBILE_APP_LOGGER).info("Rate limits: 1 sent")

    hass.services.async_register("notify", "phone_anna", noisy)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "phone_anna")
    Context().run(logging.getLogger(MOBILE_APP_LOGGER).error, "Outside of any call")
    await hass.async_block_till_done()
    await runtime.store.async_flush()

    assert (await runtime.store.async_get(record.id)).status == Status.SENT


async def test_a_second_error_of_the_same_call_keeps_the_first(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", FAILED, "Something else about {}")
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "phone_anna")

    assert record.error == "Error sending notification to phone_anna"


async def test_a_nested_group_fails_once_every_phone_failed(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", FAILED)
    _phone(hass, "phone_ben", FAILED)
    await _family(hass, nested=True)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "family")

    assert record.status == Status.FAILED
    assert [call.channel for call in record.inner_calls if call.group] == ["notify.kids"]


async def test_an_error_naming_another_device_is_not_the_calls(hass: HomeAssistant) -> None:
    anna = MockConfigEntry(domain="mobile_app", title="Anna's phone")
    ben = MockConfigEntry(domain="mobile_app", title="Ben's phone")
    for entry in (anna, ben):
        entry.add_to_hass(hass)

    with patch.object(failures, "mobile_app_entry", return_value=anna):
        assert failures._names_target(
            hass, "notify.mobile_app_annas_phone", "Error sending notification to Anna's phone"
        )
        assert not failures._names_target(
            hass, "notify.mobile_app_annas_phone", "Error sending notification to Ben's phone"
        )
        assert failures._names_target(hass, "notify.mobile_app_annas_phone", "error_sending_notification")
    with patch.object(failures, "mobile_app_entry", return_value=None):
        assert failures._names_target(hass, "notify.mobile_app", "Error sending notification to Ben's phone")


async def test_a_timeout_leaves_the_notification_unconfirmed_without_a_failed_event(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", TIMEOUT)
    runtime = await _setup(hass)
    events = async_capture_events(hass, EVENT_FAILED)
    unconfirmed = async_capture_events(hass, EVENT_UNCONFIRMED)

    record = await _send(hass, runtime, "phone_anna")
    await hass.async_block_till_done(wait_background_tasks=True)

    assert (record.status, record.error, record.unconfirmed) == (
        Status.UNCONFIRMED,
        "Timeout sending notification to phone_anna",
        True,
    )
    assert events == []
    assert [(e.data["id"], e.data["status"], e.data["error"]) for e in unconfirmed] == [
        (record.id, "unconfirmed", "Timeout sending notification to phone_anna")
    ]


async def test_a_timed_out_member_beside_a_sent_one_makes_the_group_mixed(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", TIMEOUT)
    _phone(hass, "phone_ben")
    await _family(hass)
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "family")

    assert (record.status, record.counts_as, record.error) == (Status.MIXED, Status.UNCONFIRMED, None)
    assert {call.channel: call.unconfirmed for call in record.inner_calls} == {
        "notify.phone_anna": True,
        "notify.phone_ben": False,
    }


async def test_a_group_with_a_failed_and_a_timed_out_member_is_mixed(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna", TIMEOUT)
    _phone(hass, "phone_ben", FAILED)
    await _family(hass)
    runtime = await _setup(hass)
    events = async_capture_events(hass, EVENT_FAILED)
    unconfirmed = async_capture_events(hass, EVENT_UNCONFIRMED)

    record = await _send(hass, runtime, "family")
    await hass.async_block_till_done(wait_background_tasks=True)

    assert record.status == Status.MIXED
    assert [event.data["failed_calls"] for event in events] == [
        [{"channel": "notify.phone_ben", "error": "Error sending notification to phone_ben"}]
    ]
    assert [event.data["unconfirmed_calls"] for event in unconfirmed] == [
        [{"channel": "notify.phone_anna", "error": "Timeout sending notification to phone_anna"}]
    ]


def _broadcast(hass: HomeAssistant, *titles: str, error: str) -> None:
    """notify.notify of the Companion app, sending to a phone of each title and logging the error."""
    targets = {f"mobile_app_{index}": f"webhook-{index}" for index in range(len(titles))}
    for webhook, title in zip(targets.values(), titles, strict=True):
        MockConfigEntry(domain="mobile_app", title=title, data={"webhook_id": webhook}).add_to_hass(hass)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets, _service_name="notify")
    )
    _phone(hass, "notify", error)


async def test_a_failed_phone_of_notify_notify_makes_it_mixed(hass: HomeAssistant) -> None:
    _broadcast(hass, "Anna's phone", "Ben's phone", error=FAILED.format("Ben's phone"))
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "notify")

    assert record.status == Status.MIXED
    assert [(c.channel, c.error) for c in record.inner_calls] == [
        ("notify.mobile_app_0", None),
        ("notify.mobile_app_1", "Error sending notification to Ben's phone"),
    ]


async def test_an_error_naming_another_phone_goes_to_that_phones_call(hass: HomeAssistant) -> None:
    _broadcast(hass, "Anna's phone", "Ben's phone", "Carl's phone", error=FAILED.format("Carl's phone"))
    hass.services.async_register("notify", "mobile_app_2", lambda call: None)
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "mobile_app_2", {"message": "Earlier"}, blocking=True)
    data = {"message": "Dinner", "target": ["webhook-0", "webhook-1"]}
    await hass.services.async_call("notify", "notify", data, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    records = {r.message: r for r in (await runtime.store.async_query(Query())).records}

    assert (records["Dinner"].status, records["Earlier"].status) == (Status.SENT, Status.FAILED)


async def test_an_error_naming_phones_of_the_same_name_marks_none_of_them(hass: HomeAssistant) -> None:
    _broadcast(hass, "iPhone", "iPhone", error=FAILED.format("iPhone"))
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "notify")

    assert record.status == Status.SENT
    assert [c.error for c in record.inner_calls] == [None, None]


async def test_a_late_error_goes_to_the_device_its_message_ends_with(hass: HomeAssistant) -> None:
    targets = {"mobile_app_iphone": "hook-a", "mobile_app_iphone_15": "hook-b", "mobile_app_my_iphone_15": "hook-c"}
    for webhook, title in zip(targets.values(), ("iPhone", "iPhone 15", "My iPhone 15"), strict=True):
        MockConfigEntry(domain="mobile_app", title=title, data={"webhook_id": webhook}).add_to_hass(hass)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets)
    )
    # The shorter names were called last, so the latest call to a name that is part of another's comes first.
    calls = [SentCall(f"record-{target}", f"notify.{target}", 100.0 - i) for i, target in enumerate(targets)][::-1]

    with patch.object(failures, "recent_calls", calls):
        found = {
            title: failures._latest_call_to(hass, FAILED.format(title), 102.0)
            for title in ("iPhone", "iPhone 15", "My iPhone 15")
        }

    assert {title: call.record_id if call else None for title, call in found.items()} == {
        "iPhone": "record-mobile_app_iphone",
        "iPhone 15": "record-mobile_app_iphone_15",
        "My iPhone 15": "record-mobile_app_my_iphone_15",
    }


async def test_a_member_a_group_could_not_reach_fails(hass: HomeAssistant) -> None:
    async def rejects(call: ServiceCall) -> None:
        raise HomeAssistantError("The pager is offline")

    hass.services.async_register("notify", "pager", rejects)
    _phone(hass, "phone_anna")
    group = {"platform": "group", "name": "staff", "services": [{"action": a} for a in ("phone_anna", "pager", "gone")]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)

    record = await _send(hass, runtime, "staff")

    # The pager raised, and notify.gone does not exist, so it made no call: the group logs both, and both fail.
    assert record.status == Status.MIXED
    assert {call.channel: bool(call.error) for call in record.inner_calls} == {
        "notify.phone_anna": False,
        "notify.pager": True,
        "notify.gone": True,
    }


async def test_an_error_reading_a_push_error_does_not_reach_the_call(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    _phone(hass, "phone_anna", FAILED)
    runtime = await _setup(hass)

    with patch.object(runtime.store, "mark_failed", side_effect=RuntimeError("unexpected")):
        record = await _send(hass, runtime, "phone_anna")

    assert record.status == Status.SENT
    assert f"Could not read what {MOBILE_APP_LOGGER} logged" in caplog.text


async def test_an_error_reading_a_group_error_does_not_reach_the_call(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    _phone(hass, "phone_anna")
    group = {"platform": "group", "name": "staff", "services": [{"action": a} for a in ("phone_anna", "gone")]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)

    with patch.object(runtime.store, "fail_member", side_effect=RuntimeError("unexpected")):
        record = await _send(hass, runtime, "staff")

    assert [call.channel for call in record.inner_calls] == ["notify.phone_anna"]
    assert f"Could not read what {GROUP_LOGGER} logged" in caplog.text


async def test_a_member_the_group_could_not_reach_keeps_what_the_tag_would_end(hass: HomeAssistant) -> None:
    _phone(hass, "phone_anna")
    _phone(hass, "phone_ben")
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna", "phone_ben": "webhook-ben"})
    )
    await _family(hass)
    runtime = await _setup(hass)
    tagged = {"message": "Dinner", "data": {"tag": "dinner"}}
    await hass.services.async_call("notify", "family", tagged, blocking=True)

    async def unreachable(call: ServiceCall) -> None:
        raise HomeAssistantError("Ben's phone is not connected")

    hass.services.async_register("notify", "phone_ben", unreachable)
    clear = {**tagged, "message": "clear_notification"}
    await hass.services.async_call("notify", "family", clear, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()

    # clear_notification to phones only is no record: Ben's phone still shows the notification.
    (record,) = (await runtime.store.async_query(Query())).records
    assert record.status == Status.MIXED
    assert {call.channel: call.state for call in record.inner_calls} == {
        "notify.phone_anna": Status.WITHDRAWN,
        "notify.phone_ben": Status.SENT,
    }


async def test_a_phone_the_group_could_not_reach_with_clear_notification_is_no_device_of_it(
    hass: HomeAssistant,
) -> None:
    _phone(hass, "phone_anna")
    _phone(hass, "pager")
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna"})
    )
    group = {"platform": "group", "name": "staff", "services": [{"action": a} for a in ("phone_anna", "pager")]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    tagged = {"message": "Dinner", "data": {"tag": "dinner"}}
    await hass.services.async_call("notify", "staff", tagged, blocking=True)

    async def unreachable(call: ServiceCall) -> None:
        raise HomeAssistantError("Anna's phone is not connected")

    hass.services.async_register("notify", "phone_anna", unreachable)
    await hass.services.async_call("notify", "staff", {**tagged, "message": "clear_notification"}, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()

    # The pager gets it as text; Anna's phone, which got it as a command, still shows the notification.
    clear, dinner = (await runtime.store.async_query(Query())).records
    assert [(call.channel, call.state) for call in clear.inner_calls] == [("notify.pager", Status.SENT)]
    assert dinner.status == Status.SENT


async def test_a_group_of_phones_that_fails_with_clear_notification_is_no_device_of_it(hass: HomeAssistant) -> None:
    for name in ("phone_anna", "phone_ben", "pager"):
        _phone(hass, name)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna", "phone_ben": "webhook-ben"})
    )
    groups = [
        {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}, {"action": "phone_ben"}]},
        {"platform": "group", "name": "house", "services": [{"action": "family"}, {"action": "pager"}]},
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    tagged = {"message": "Dinner", "data": {"tag": "dinner"}}
    await hass.services.async_call("notify", "house", tagged, blocking=True)

    async def rejected(call: ServiceCall) -> None:
        raise HomeAssistantError("The family group is not set up")

    hass.services.async_register("notify", "family", rejected)
    await hass.services.async_call("notify", "house", {**tagged, "message": "clear_notification"}, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()

    # notify.family reaches only phones, which get it as a command: the pager's record does not hold it.
    clear, _ = (await runtime.store.async_query(Query())).records
    assert [(call.channel, call.state) for call in clear.inner_calls] == [("notify.pager", Status.SENT)]
    assert clear.status == Status.SENT


async def test_a_phone_a_nested_group_could_not_reach_with_clear_notification_is_no_device_of_it(
    hass: HomeAssistant,
) -> None:
    for name in ("phone_anna", "pager", "tv"):
        _phone(hass, name)
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna"})
    )
    groups = [
        {"platform": "group", "name": "staff", "services": [{"action": "phone_anna"}, {"action": "pager"}]},
        {"platform": "group", "name": "house", "services": [{"action": "staff"}, {"action": "tv"}]},
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    tagged = {"message": "Dinner", "data": {"tag": "dinner"}}
    await hass.services.async_call("notify", "house", tagged, blocking=True)

    async def unreachable(call: ServiceCall) -> None:
        raise HomeAssistantError("Anna's phone is not connected")

    hass.services.async_register("notify", "phone_anna", unreachable)
    await hass.services.async_call("notify", "house", {**tagged, "message": "clear_notification"}, blocking=True)
    await hass.async_block_till_done()
    await runtime.store.async_flush()

    clear, _ = (await runtime.store.async_query(Query())).records
    assert clear.status == Status.SENT
    assert {call.channel for call in clear.inner_calls} == {"notify.staff", "notify.pager", "notify.tv"}


def test_a_failure_reopens_only_what_the_call_ended_on_that_device() -> None:
    close = TagClose("notify", "door", frozenset({"notify.phone_anna"}), Status.REPLACED, dt_util.utcnow(), ORIGIN)
    store = MagicMock()
    call = SentCall("record", "notify.family", 0.0, closes=(close,))

    failures._fail(store, call, "notify.pager", "Error sending notification")
    failures._fail(store, call, "notify.phone_anna", "Error sending notification")

    store.reopen_tagged.assert_called_once_with(close, "notify.phone_anna")
