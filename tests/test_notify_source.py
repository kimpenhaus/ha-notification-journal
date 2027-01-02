"""Tests of recording notify calls: recipients, groups and origin."""

import asyncio
from types import SimpleNamespace

import pytest
from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, MockModule, async_capture_events, mock_integration

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import (
    CONF_EXCLUDED_CHANNELS,
    CONF_RECORD_NOTIFY,
    DEFAULT_OPTIONS,
    DOMAIN,
    EVENT_FAILED,
)
from custom_components.notification_journal.models import (
    NotificationRecord,
    Origin,
    OriginKind,
    RecipientKind,
    Status,
    tag_of,
)
from custom_components.notification_journal.origin import replayed_origins
from custom_components.notification_journal.store import Query


@pytest.fixture
async def phones(hass: HomeAssistant) -> list[ServiceCall]:
    """Two plain notify actions and a legacy group "family" over both."""
    calls: list[ServiceCall] = []
    for name in ("phone_anna", "phone_ben"):
        hass.services.async_register("notify", name, calls.append)
    assert await async_setup_component(
        hass,
        "notify",
        {
            "notify": [
                {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}, {"action": "phone_ben"}]}
            ]
        },
    )
    await hass.async_block_till_done()
    return calls


@pytest.fixture
async def anna(hass: HomeAssistant) -> str:
    """Anna is a person whose companion app is behind notify.phone_anna."""
    user = await hass.auth.async_create_user("Anna")
    hass.states.async_set("person.anna", "home", {"user_id": user.id, "friendly_name": "Anna"})
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna"})
    )
    MockConfigEntry(domain="mobile_app", data={"webhook_id": "webhook-anna", "user_id": user.id}).add_to_hass(hass)
    return user.id


async def _setup(hass: HomeAssistant, **options: object) -> RuntimeData:
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def _records(runtime: RuntimeData) -> list[NotificationRecord]:
    await runtime.store.async_flush()
    return (await runtime.store.async_query(Query(limit=1000))).records


async def _only(runtime: RuntimeData) -> NotificationRecord:
    records = await _records(runtime)
    assert len(records) == 1, records
    return records[0]


async def test_a_title_that_is_no_text_is_recorded_as_text(hass: HomeAssistant, phones: list) -> None:
    """Home Assistant makes bytes of a template that renders to `b'…'`."""
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "phone_ben", {"title": b"Garage", "message": "Door open"}, blocking=True)

    assert (await _only(runtime)).title == "b'Garage'"


async def test_direct_call_records_message_title_and_data(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)

    await hass.services.async_call(
        "notify", "phone_ben", {"title": "Garage", "message": "Door open", "data": {"tag": "garage"}}, blocking=True
    )

    record = await _only(runtime)
    assert (record.channel, record.title, record.message) == ("notify.phone_ben", "Garage", "Door open")
    assert record.data == {"data": {"tag": "garage"}}
    assert [(r.kind, r.id) for r in record.recipients] == [(RecipientKind.CHANNEL, "notify.phone_ben")]
    assert record.group is None
    assert record.inner_calls == []


async def test_companion_app_resolves_to_person(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "phone_anna", {"message": "Hi"}, blocking=True)

    recipient = (await _only(runtime)).recipients[0]
    assert (recipient.kind, recipient.id, recipient.name, recipient.user_id) == (
        RecipientKind.PERSON,
        "person.anna",
        "Anna",
        anna,
    )


async def test_companion_app_without_person_shows_device_name(hass: HomeAssistant, phones: list) -> None:
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_ben": "webhook-ben"})
    )
    MockConfigEntry(
        domain="mobile_app", data={"webhook_id": "webhook-ben", "user_id": "nobody", "device_name": "Ben's phone "}
    ).add_to_hass(hass)
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "phone_ben", {"message": "Hi"}, blocking=True)

    recipient = (await _only(runtime)).recipients[0]
    assert (recipient.kind, recipient.id, recipient.name) == (RecipientKind.CHANNEL, "notify.phone_ben", "Ben's phone")


async def test_group_call_is_one_record_with_inner_calls(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    await hass.async_block_till_done()

    assert len(phones) == 2
    record = await _only(runtime)
    assert record.group == "notify.family"
    assert {r.id for r in record.recipients} == {"person.anna", "notify.phone_ben"}
    assert sorted(call.channel for call in record.inner_calls) == ["notify.phone_anna", "notify.phone_ben"]
    assert record.user_ids == {anna}


async def _automations(hass: HomeAssistant, *automations: dict) -> None:
    assert await async_setup_component(hass, "automation", {"automation": list(automations)})
    await hass.async_block_till_done()


def _last_run(hass: HomeAssistant, key: str) -> str:
    return list(hass.data[DATA_TRACE][key].runs)[-1]


def _assert_last_run(hass: HomeAssistant, origin: Origin | None, key: str) -> None:
    assert origin is not None
    assert (origin.entity_id, origin.trace_key, origin.run_id) == (key, key, _last_run(hass, key))


async def test_call_from_automation_carries_exact_trace(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)
    await _automations(
        hass,
        {
            "id": "garage_door",
            "alias": "Garage door",
            "triggers": {"trigger": "event", "event_type": "garage_open"},
            "actions": [
                {"action": "notify.family", "data": {"message": "Garage open"}},
                {"action": "notify.phone_ben", "data": {"message": "Close it"}},
            ],
        },
    )

    hass.bus.async_fire("garage_open")
    await hass.async_block_till_done()

    records = await _records(runtime)
    assert [r.message for r in records] == ["Close it", "Garage open"]
    for record in records:
        assert record.origin.kind is OriginKind.AUTOMATION
        assert record.origin.name == "Garage door"
        _assert_last_run(hass, record.origin, "automation.garage_door")
    assert len(records[1].inner_calls) == 2
    assert records[0].inner_calls == []


@pytest.fixture
async def level(hass: HomeAssistant) -> None:
    """input_number.level at 50."""
    assert await async_setup_component(
        hass, "input_number", {"input_number": {"level": {"min": 0, "max": 100, "initial": 50}}}
    )


REFRESH = {
    "id": "refresh",
    "alias": "Refresh",
    "triggers": {"trigger": "event", "event_type": "refresh"},
    "actions": [
        {"action": "input_number.set_value", "target": {"entity_id": "input_number.level"}, "data": {"value": 10}}
    ],
}
"""An automation that sets input_number.level to 10 on the event "refresh"."""

NOTIFY_LOW = {"action": "notify.phone_ben", "data": {"message": "Level low"}}


def _without_id(automation: dict) -> dict:
    return {key: value for key, value in automation.items() if key != "id"}


def _low_level(*actions: dict, entity_id: str = "input_number.level") -> dict:
    """An automation that runs when the entity falls below 20."""
    return {
        "id": "low_level",
        "alias": "Low level",
        "triggers": {"trigger": "numeric_state", "entity_id": entity_id, "below": 20},
        "actions": list(actions),
    }


async def _refresh(hass: HomeAssistant, runtime: RuntimeData, *automations: dict) -> NotificationRecord:
    """Set up the automations, fire "refresh" and return the only notification."""
    await _automations(hass, *automations)
    hass.bus.async_fire("refresh")
    await hass.async_block_till_done()
    return await _only(runtime)


@pytest.mark.usefixtures("phones", "level")
@pytest.mark.parametrize(
    ("refresh", "action"),
    [
        (REFRESH, NOTIFY_LOW),
        (_without_id(REFRESH), NOTIFY_LOW),
        (REFRESH, {"action": "persistent_notification.create", "data": {"message": "Level low"}}),
    ],
    ids=["notify", "starter_without_trace", "bell"],
)
async def test_call_from_automation_started_by_another_one_has_its_own_trace(
    hass: HomeAssistant, refresh: dict, action: dict
) -> None:
    runtime = await _setup(hass)

    record = await _refresh(hass, runtime, refresh, _low_level(action))

    _assert_last_run(hass, record.origin, "automation.low_level")


@pytest.mark.usefixtures("phones")
async def test_call_from_automation_started_by_a_state_change_has_its_trace(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    hass.states.async_set("sensor.level", "50")
    await _automations(hass, _low_level(NOTIFY_LOW, entity_id="sensor.level"))

    hass.states.async_set("sensor.level", "10")
    await hass.async_block_till_done()

    _assert_last_run(hass, (await _only(runtime)).origin, "automation.low_level")


@pytest.mark.usefixtures("phones", "level")
async def test_call_from_script_run_by_automation_is_the_script(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    assert await async_setup_component(hass, "script", {"script": {"warn": {"sequence": [NOTIFY_LOW]}}})

    record = await _refresh(hass, runtime, REFRESH, _low_level({"action": "script.warn"}))

    assert record.origin.kind is OriginKind.SCRIPT
    _assert_last_run(hass, record.origin, "script.warn")


@pytest.mark.usefixtures("level")
async def test_call_after_a_script_ended_is_the_automation(hass: HomeAssistant) -> None:
    async def push(call: ServiceCall) -> None:
        await asyncio.sleep(0)

    hass.services.async_register("notify", "phone_ben", push)
    runtime = await _setup(hass)
    assert await async_setup_component(hass, "script", {"script": {"mark": {"sequence": [{"event": "marked"}]}}})

    record = await _refresh(hass, runtime, REFRESH, _low_level({"action": "script.mark"}, NOTIFY_LOW))

    _assert_last_run(hass, record.origin, "automation.low_level")


def _assert_automation_without_trace(origin: Origin) -> None:
    assert (origin.kind, origin.entity_id, origin.name) == (OriginKind.AUTOMATION, "automation.low_level", "Low level")
    assert (origin.trace_key, origin.run_id) == (None, None)


@pytest.mark.usefixtures("phones", "level")
@pytest.mark.parametrize(
    "action",
    [NOTIFY_LOW, {"action": "persistent_notification.create", "data": {"message": "Level low"}}],
    ids=["notify", "bell"],
)
async def test_call_from_automation_without_id_started_by_another_one_is_that_automation(
    hass: HomeAssistant, action: dict
) -> None:
    runtime = await _setup(hass)

    record = await _refresh(hass, runtime, REFRESH, _without_id(_low_level(action)))

    _assert_automation_without_trace(record.origin)


@pytest.mark.usefixtures("phones")
async def test_call_from_automation_without_id_started_by_an_event_is_that_automation(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    await _automations(
        hass, {**_without_id(_low_level(NOTIFY_LOW)), "triggers": {"trigger": "event", "event_type": "low"}}
    )

    hass.bus.async_fire("low")
    await hass.async_block_till_done()

    _assert_automation_without_trace((await _only(runtime)).origin)


@pytest.mark.usefixtures("phones", "level")
async def test_call_from_script_run_by_automation_without_id_is_the_script(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    assert await async_setup_component(hass, "script", {"script": {"warn": {"sequence": [NOTIFY_LOW]}}})

    record = await _refresh(hass, runtime, REFRESH, _without_id(_low_level({"action": "script.warn"})))

    assert record.origin.kind is OriginKind.SCRIPT
    _assert_last_run(hass, record.origin, "script.warn")


@pytest.mark.usefixtures("level")
async def test_call_after_a_script_ended_is_the_automation_without_id(hass: HomeAssistant) -> None:
    async def push(call: ServiceCall) -> None:
        await asyncio.sleep(0)

    hass.services.async_register("notify", "phone_ben", push)
    runtime = await _setup(hass)
    assert await async_setup_component(hass, "script", {"script": {"mark": {"sequence": [{"event": "marked"}]}}})

    record = await _refresh(hass, runtime, REFRESH, _without_id(_low_level({"action": "script.mark"}, NOTIFY_LOW)))

    _assert_automation_without_trace(record.origin)


@pytest.mark.usefixtures("phones", "level")
@pytest.mark.parametrize("with_id", [True, False], ids=["late", "without_id"])
async def test_call_after_a_script_still_running_for_another_automation_is_the_automation(
    hass: HomeAssistant, with_id: bool
) -> None:
    """With `id`, the automation starts while the level's change is being dispatched, so its calls reach the
    listeners late, outside its run."""
    runtime = await _setup(hass)
    waits = {"if": "{{ wait }}", "then": {"wait_for_trigger": {"trigger": "event", "event_type": "done"}}}
    script = {"announce": {"mode": "parallel", "fields": {"wait": {}}, "sequence": [waits]}}
    assert await async_setup_component(hass, "script", {"script": script})
    low = _low_level({"action": "script.announce", "data": {"wait": False}}, NOTIFY_LOW)
    other = {
        "id": "other",
        "triggers": {"trigger": "event", "event_type": "other"},
        "actions": [{"action": "script.announce", "data": {"wait": True}}],
    }
    await _automations(hass, other, REFRESH, low if with_id else _without_id(low))

    for event_type in ("other", "refresh"):
        hass.bus.async_fire(event_type)
        for _ in range(10):
            await asyncio.sleep(0)
    hass.bus.async_fire("done")
    await hass.async_block_till_done()

    origin = (await _only(runtime)).origin
    if with_id:
        assert origin.kind is OriginKind.AUTOMATION
        _assert_last_run(hass, origin, "automation.low_level")
    else:
        _assert_automation_without_trace(origin)


async def test_call_by_user_has_user_origin(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)
    user = await hass.auth.async_create_user("Admin")

    await hass.services.async_call(
        "notify", "phone_ben", {"message": "Test"}, blocking=True, context=Context(user_id=user.id)
    )

    origin = (await _only(runtime)).origin
    assert (origin.kind, origin.user_id) == (OriginKind.USER, user.id)


async def _send_from(hass: HomeAssistant, path: str) -> None:
    """Call notify.phone_ben from code that Python takes for the file at `path`."""
    namespace: dict = {}
    code = (
        "async def send(hass):\n"
        "    await hass.services.async_call('notify', 'phone_ben', {'message': 'Test'}, blocking=True)\n"
    )
    exec(compile(code, path, "exec"), namespace)
    await namespace["send"](hass)


async def test_call_by_custom_integration_names_it(hass: HomeAssistant, phones: list) -> None:
    mock_integration(hass, MockModule("weather_coach", partial_manifest={"name": "Weather Coach"}))
    runtime = await _setup(hass)

    await _send_from(hass, "/config/custom_components/weather_coach/scheduler.py")

    origin = (await _only(runtime)).origin
    assert (origin.kind, origin.name, origin.integration) == (OriginKind.INTEGRATION, "Weather Coach", "weather_coach")


async def test_call_by_built_in_integration_is_home_assistant(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)

    await _send_from(hass, "/usr/src/homeassistant/homeassistant/components/alert/__init__.py")

    assert (await _only(runtime)).origin.kind is OriginKind.SYSTEM


async def test_call_without_caller_has_unknown_origin(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "phone_ben", {"message": "Test"}, blocking=True)

    assert (await _only(runtime)).origin.kind is OriginKind.UNKNOWN


async def test_excluded_channel_is_not_recorded(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["phone_ben"]})

    await hass.services.async_call("notify", "phone_ben", {"message": "Hidden"}, blocking=True)
    await hass.services.async_call("notify", "phone_anna", {"message": "Shown"}, blocking=True)

    assert (await _only(runtime)).message == "Shown"


async def test_nothing_is_recorded_when_the_source_is_off(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass, **{CONF_RECORD_NOTIFY: False})

    await hass.services.async_call("notify", "phone_ben", {"message": "x"}, blocking=True)

    assert await _records(runtime) == []


def _displays(hass: HomeAssistant) -> None:
    for entity, name in (
        ("notify.kitchen_display", "Kitchen display"),
        ("notify.hall_display", "Hall display"),
        ("notify.tv", "TV"),
    ):
        hass.states.async_set(entity, "unknown", {"friendly_name": name})
    hass.states.async_set(
        "notify.displays", "unknown", {"entity_id": ["notify.kitchen_display", "notify.hall_display"]}
    )


def _send_message(hass: HomeAssistant, *entity_ids: str, context: Context | None = None) -> None:
    hass.bus.async_fire(
        EVENT_CALL_SERVICE,
        {
            "domain": "notify",
            "service": "send_message",
            "service_data": {"entity_id": list(entity_ids), "message": "Rain"},
        },
        context=context,
    )


async def test_notify_entity_group_resolves_members(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)

    _send_message(hass, "notify.displays")
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert record.group == "notify.displays"
    assert [(r.kind, r.name) for r in record.recipients] == [
        (RecipientKind.ENTITY, "Kitchen display"),
        (RecipientKind.ENTITY, "Hall display"),
    ]


async def test_other_domains_are_ignored(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    hass.services.async_register("light", "turn_on", lambda call: None)

    await hass.services.async_call("light", "turn_on", {}, blocking=True)

    assert await _records(runtime) == []


async def test_notify_group_entity_attaches_its_member_call(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)
    context = Context()

    _send_message(hass, "notify.displays", context=context)
    _send_message(hass, "notify.kitchen_display", "notify.hall_display", context=context)
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert record.group == "notify.displays"
    assert [call.channel for call in record.inner_calls] == ["notify.kitchen_display", "notify.hall_display"]
    assert [[r.name for r in call.recipients] for call in record.inner_calls] == [["Kitchen display"], ["Hall display"]]


async def test_send_message_to_an_area(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    kitchen = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    display = registry.async_get_or_create("notify", "demo", "display", suggested_object_id="kitchen_display")
    registry.async_update_entity(display.entity_id, area_id=kitchen.id)
    hass.states.async_set(display.entity_id, "unknown", {"friendly_name": "Kitchen display"})

    hass.bus.async_fire(
        EVENT_CALL_SERVICE,
        {"domain": "notify", "service": "send_message", "service_data": {"area_id": kitchen.id, "message": "Tea"}},
    )
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert record.channel == display.entity_id
    assert record.data is None


async def test_send_message_to_none_still_reaches_its_area(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    kitchen = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    display = registry.async_get_or_create("notify", "demo", "display", suggested_object_id="kitchen_display")
    registry.async_update_entity(display.entity_id, area_id=kitchen.id)
    hass.states.async_set(display.entity_id, "unknown", {"friendly_name": "Kitchen display"})
    data = {"entity_id": "none", "area_id": kitchen.id, "message": "Tea"}

    hass.bus.async_fire(EVENT_CALL_SERVICE, {"domain": "notify", "service": "send_message", "service_data": data})
    await hass.async_block_till_done()

    assert (await _only(runtime)).channel == display.entity_id


async def test_excluded_group_drops_its_member_calls_too(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["notify.family"]})

    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    await hass.services.async_call("notify", "phone_ben", {"message": "Direct"}, blocking=True)

    assert [r.message for r in await _records(runtime)] == ["Direct"]


GARAGE_BUTTONS = {"actions": [{"action": "CLOSE_GARAGE", "title": "Close"}, {"action": "REPLY", "title": "Reply"}]}


async def _ask(hass: HomeAssistant, service: str, message: str, **data: object) -> None:
    data = {**GARAGE_BUTTONS, **data}
    await hass.services.async_call("notify", service, {"message": message, "data": data}, blocking=True)


async def _answer(hass: HomeAssistant, user_id: str | None, **data: object) -> None:
    hass.bus.async_fire("mobile_app_notification_action", data, context=Context(user_id=user_id))
    await hass.async_block_till_done()


async def test_answer_is_attached_to_the_notification(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "Garage door is open")

    await _answer(hass, anna, action="CLOSE_GARAGE")
    await _answer(hass, anna, action="REPLY", reply_text="Closing it from the car")

    answers = (await _only(runtime)).answers
    assert [(a.action, a.user_id, a.reply_text) for a in answers] == [
        ("CLOSE_GARAGE", anna, None),
        ("REPLY", anna, "Closing it from the car"),
    ]


async def test_answer_goes_to_the_latest_notification_of_the_user(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "first")
    await _ask(hass, "phone_anna", "second")
    await _ask(hass, "phone_ben", "for someone else")

    await _answer(hass, anna, action="CLOSE_GARAGE")
    await _answer(hass, None, action="CLOSE_GARAGE")

    answered = {r.message: [a.user_id for a in r.answers] for r in await _records(runtime)}
    assert answered == {"first": [], "second": [anna], "for someone else": [None]}


@pytest.mark.parametrize(
    ("sent", "answered"),
    [
        ({"tag": "garage", "message": "tagged"}, "tagged"),
        ({"tag": "garage", "message": "not recorded"}, "tagged"),
        ({"tag": "garage", "message": "untagged"}, "untagged"),
        ({"tag": "of a group", "message": "tagged"}, "tagged"),
        ({"tag": "5", "message": "not recorded"}, "numbered"),
        ({"tag": "of a group", "message": "listed"}, "listed"),
        ({"tag": "of a group", "message": "not recorded"}, "untagged"),
        ({"message": "tagged"}, "tagged"),
        ({"message": "not recorded"}, "untagged"),
        ({"tag": "", "message": ""}, "latest"),
        ({"tag": ["garage"], "message": {"text": "tagged"}}, "latest"),
        ({}, "latest"),
    ],
)
async def test_answer_goes_to_the_notification_whose_tag_or_message_it_names(
    hass: HomeAssistant, phones: list, anna: str, sent: dict[str, object], answered: str
) -> None:
    """Android sends a number back as text. A list is no tag, and one a group adds for some of its phones is not on
    the record."""
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "tagged", tag="garage")
    await _ask(hass, "phone_anna", "numbered", tag=5)
    await _ask(hass, "phone_anna", "listed", tag=["garage"])
    await _ask(hass, "phone_anna", "untagged")
    await _ask(hass, "phone_anna", "latest", tag="door")

    await _answer(hass, anna, action="CLOSE_GARAGE", **sent)

    assert [r.message for r in await _records(runtime) if r.answers] == [answered]


async def test_answer_from_android_without_a_tag_goes_to_the_notification_without_one(
    hass: HomeAssistant, phones: list, anna: str
) -> None:
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "Garage door is open")
    await _ask(hass, "phone_anna", "Garage door is open", tag="garage")

    await _answer(hass, anna, action="CLOSE_GARAGE", message="Garage door is open")

    assert [tag_of(r.data) for r in await _records(runtime) if r.answers] == [None]


async def test_answer_to_a_notification_that_is_not_recorded_is_dropped(
    hass: HomeAssistant, phones: list, anna: str
) -> None:
    """It names another tag and another message than the one recorded has, as when the channel is skipped."""
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "Garage door is open", tag="garage")

    await _answer(hass, anna, action="CLOSE_GARAGE", tag="door", message="Front door is open")

    assert (await _only(runtime)).answers == []


async def test_answer_without_a_matching_button_is_dropped(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)
    await _ask(hass, "phone_anna", "Garage door is open")

    await _answer(hass, anna, action="SOMETHING_ELSE")
    await _answer(hass, anna)

    assert (await _only(runtime)).answers == []


async def _statuses(runtime: RuntimeData) -> list[tuple[str, Status]]:
    return [(r.message, r.status) for r in reversed(await _records(runtime))]


@pytest.fixture
def companion(hass: HomeAssistant, phones: list) -> list:
    """Both phones are Companion apps."""
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"phone_anna": "webhook-anna", "phone_ben": "webhook-ben"})
    )
    return phones


async def _command(hass: HomeAssistant, service: str, message: str, **data: object) -> None:
    await hass.services.async_call("notify", service, {"message": message, "data": data}, blocking=True)
    await hass.async_block_till_done()


async def _send(hass: HomeAssistant, service: str, message: str, tag: str | None = "garage") -> None:
    await _command(hass, service, message, tag=tag)


async def test_tag_replaces_earlier_notification_on_the_same_device(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "phone_ben", "Door open")
    await _send(hass, "phone_anna", "Door open")
    await _send(hass, "phone_ben", "Door closed")

    assert await _statuses(runtime) == [
        ("Door open", Status.REPLACED),
        ("Door open", Status.SENT),
        ("Door closed", Status.SENT),
    ]
    first, _, newer = reversed(await _records(runtime))
    assert (first.status_time, first.status_by) == (newer.time, newer.origin)


def _device_states(record: NotificationRecord) -> dict[str, Status]:
    return {call.channel: call.state for call in record.inner_calls}


async def test_tag_replaces_a_group_on_each_phone(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "family", "Dinner")
    await _send(hass, "phone_anna", "Dinner soon")
    assert await _statuses(runtime) == [("Dinner", Status.MIXED), ("Dinner soon", Status.SENT)]
    dinner, soon = reversed(await _records(runtime))
    assert _device_states(dinner) == {"notify.phone_anna": Status.REPLACED, "notify.phone_ben": Status.SENT}
    anna = next(call for call in dinner.inner_calls if call.channel == "notify.phone_anna")
    assert (anna.ended_time, anna.ended_by) == (soon.time, soon.origin)
    assert soon.replaces == [dinner.id]

    await _send(hass, "family", "Dinner now")
    assert await _statuses(runtime) == [
        ("Dinner", Status.REPLACED),
        ("Dinner soon", Status.REPLACED),
        ("Dinner now", Status.SENT),
    ]
    now = (await _records(runtime))[0]
    assert sorted(now.replaces) == sorted([dinner.id, soon.id])


async def test_clear_notification_withdraws_and_is_no_record(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "family", "Dinner")
    await _send(hass, "phone_ben", "Door open")
    await _send(hass, "family", "clear_notification")

    assert len(companion) == 5
    # "Door open" replaced "Dinner" on Ben's phone before; each phone keeps what happened on it last.
    assert await _statuses(runtime) == [("Dinner", Status.MIXED), ("Door open", Status.WITHDRAWN)]
    dinner = (await _records(runtime))[-1]
    assert _device_states(dinner) == {"notify.phone_anna": Status.WITHDRAWN, "notify.phone_ben": Status.REPLACED}


@pytest.mark.usefixtures("companion", "level")
async def test_withdrawal_by_automation_started_by_another_one_names_it(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    await _send(hass, "phone_ben", "Level low", tag="level")
    clear = {"action": "notify.phone_ben", "data": {"message": "clear_notification", "data": {"tag": "level"}}}

    record = await _refresh(hass, runtime, REFRESH, _low_level(clear))

    assert record.status is Status.WITHDRAWN
    _assert_last_run(hass, record.status_by, "automation.low_level")


async def test_clear_notification_without_tag_stays_a_record(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "phone_ben", "Door open")
    await _send(hass, "phone_ben", "clear_notification", tag=None)

    assert await _statuses(runtime) == [("Door open", Status.SENT), ("clear_notification", Status.SENT)]


async def test_tag_of_an_excluded_channel_changes_nothing(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["notify.phone_ben"]})

    await _send(hass, "family", "Dinner")
    await _send(hass, "phone_ben", "clear_notification")

    assert await _statuses(runtime) == [("Dinner", Status.SENT)]


async def test_tag_counts_only_for_the_companion_app(hass: HomeAssistant, phones: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "phone_ben", "Door open")
    await _send(hass, "phone_ben", "Door closed")
    await _send(hass, "phone_ben", "clear_notification")

    assert await _statuses(runtime) == [
        ("Door open", Status.SENT),
        ("Door closed", Status.SENT),
        ("clear_notification", Status.SENT),
    ]


async def test_clear_notification_reaching_another_service_is_recorded(
    hass: HomeAssistant, phones: list, anna: str
) -> None:
    runtime = await _setup(hass)

    await _send(hass, "family", "Dinner")
    await _send(hass, "family", "clear_notification")

    # Ben's notify action is no Companion app: it keeps the text, and gets the command as text.
    assert await _statuses(runtime) == [("Dinner", Status.MIXED), ("clear_notification", Status.SENT)]
    clear, dinner = await _records(runtime)
    assert _device_states(dinner) == {"notify.phone_anna": Status.WITHDRAWN, "notify.phone_ben": Status.SENT}
    assert [call.channel for call in clear.inner_calls] == ["notify.phone_ben"]
    assert all(r.user_id != anna for r in clear.all_recipients)
    assert clear.replaces == [dinner.id]


async def test_commands_to_the_companion_app_are_not_recorded(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "phone_ben", "Door open")
    await _command(hass, "phone_ben", "request_location_update")
    await _command(hass, "phone_ben", "command_dnd", command="priority_only", tag="garage")
    await _command(hass, "family", "kiosk_reload")

    assert len(companion) == 5
    assert await _statuses(runtime) == [("Door open", Status.SENT)]


async def test_command_reaching_another_service_is_recorded(hass: HomeAssistant, phones: list, anna: str) -> None:
    runtime = await _setup(hass)

    await _command(hass, "phone_ben", "clear_badge")
    await _command(hass, "family", "command_volume_level", command=5, media_stream="music_stream")

    assert await _statuses(runtime) == [("clear_badge", Status.SENT), ("command_volume_level", Status.SENT)]


async def test_spoken_notification_is_recorded_with_its_text(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _command(hass, "phone_ben", "TTS", tts_text="The washing machine is done")

    record = await _only(runtime)
    assert (record.message, record.spoken_text) == ("TTS", "The washing machine is done")
    found = await runtime.store.async_query(Query(text="washing"))
    assert [r.id for r in found.records] == [record.id]


async def test_spoken_notification_replaces_nothing(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _send(hass, "phone_ben", "Door open")
    await _command(hass, "phone_ben", "TTS", tts_text="The door is still open", tag="garage")

    assert await _statuses(runtime) == [("Door open", Status.SENT), ("TTS", Status.SENT)]


async def test_text_that_only_starts_like_a_command_is_recorded(hass: HomeAssistant, companion: list) -> None:
    runtime = await _setup(hass)

    await _command(hass, "phone_ben", "kiosk_mode was turned off")

    assert (await _only(runtime)).message == "kiosk_mode was turned off"


@pytest.fixture
async def broadcast(hass: HomeAssistant) -> dict[str, str]:
    """notify.notify, the Companion app's own action, reaches Anna's and Ben's phones; returns their user ids."""
    users = {}
    targets = {}
    for name in ("Anna", "Ben"):
        user = await hass.auth.async_create_user(name)
        slug = name.lower()
        hass.states.async_set(f"person.{slug}", "home", {"user_id": user.id, "friendly_name": name})
        MockConfigEntry(
            domain="mobile_app", title=f"{name}'s phone", data={"webhook_id": f"webhook-{slug}", "user_id": user.id}
        ).add_to_hass(hass)
        targets[f"mobile_app_{slug}"] = f"webhook-{slug}"
        users[slug] = user.id
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets, _service_name="notify")
    )
    for service in ("notify", *targets):
        hass.services.async_register("notify", service, lambda call: None)
    return users


async def test_notify_notify_reaches_every_phone_of_the_companion_app(
    hass: HomeAssistant, broadcast: dict[str, str]
) -> None:
    runtime = await _setup(hass)

    await _send(hass, "notify", "Dinner")
    [record] = await _records(runtime)
    hers = (await runtime.store.async_query(Query(user_id=broadcast["anna"]))).records

    assert record.group == "notify.notify"
    assert [r.id for r in record.recipients] == ["person.anna", "person.ben"]
    assert [(c.channel, [r.id for r in c.recipients]) for c in record.inner_calls] == [
        ("notify.mobile_app_anna", ["person.anna"]),
        ("notify.mobile_app_ben", ["person.ben"]),
    ]
    assert [r.id for r in hers] == [record.id]


async def test_notify_notify_with_a_target_reaches_only_that_phone(
    hass: HomeAssistant, broadcast: dict[str, str]
) -> None:
    runtime = await _setup(hass)

    data = {"message": "Dinner", "target": ["webhook-ben"]}
    await hass.services.async_call("notify", "notify", data, blocking=True)
    [record] = await _records(runtime)

    assert [c.channel for c in record.inner_calls] == ["notify.mobile_app_ben"]
    assert [r.id for r in record.recipients] == ["person.ben"]


async def test_notify_notify_replaces_and_withdraws_by_tag_on_every_phone(
    hass: HomeAssistant, broadcast: dict[str, str]
) -> None:
    runtime = await _setup(hass)

    await _send(hass, "mobile_app_anna", "Door open")
    await _send(hass, "notify", "Door open")
    await _send(hass, "notify", "Door closed")
    await _command(hass, "notify", "clear_notification", tag="garage")

    assert await _statuses(runtime) == [
        ("Door open", Status.REPLACED),
        ("Door open", Status.REPLACED),
        ("Door closed", Status.WITHDRAWN),
    ]


async def test_notify_notify_leaves_out_an_excluded_phone(hass: HomeAssistant, broadcast: dict[str, str]) -> None:
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_ben"]})

    await _send(hass, "notify", "Dinner")
    [record] = await _records(runtime)

    assert [c.channel for c in record.inner_calls] == ["notify.mobile_app_anna"]
    assert [r.id for r in record.recipients] == ["person.anna"]


async def test_notify_notify_to_excluded_phones_only_is_not_recorded(
    hass: HomeAssistant, broadcast: dict[str, str]
) -> None:
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["notify.mobile_app_anna", "notify.mobile_app_ben"]})

    await _send(hass, "notify", "Dinner")

    assert await _records(runtime) == []


async def test_a_direct_call_to_a_member_after_its_group_is_a_record_of_its_own(
    hass: HomeAssistant, phones: list
) -> None:
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "family", {"message": "Motion"}, blocking=True)
    await hass.async_block_till_done()
    await hass.services.async_call("notify", "phone_anna", {"message": "Motion"}, blocking=True)
    await hass.async_block_till_done()

    direct, group = await _records(runtime)
    assert len(phones) == 3
    assert [call.channel for call in group.inner_calls] == ["notify.phone_anna", "notify.phone_ben"]
    assert (direct.channel, direct.group, direct.inner_calls) == ("notify.phone_anna", None, [])


async def test_a_member_of_a_group_entity_called_again_gets_a_record_of_its_own(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)
    context = Context()

    _send_message(hass, "notify.displays", context=context)
    _send_message(hass, "notify.kitchen_display", "notify.hall_display", context=context)
    _send_message(hass, "notify.kitchen_display", context=context)
    await hass.async_block_till_done()

    direct, group = await _records(runtime)
    assert [call.channel for call in group.inner_calls] == ["notify.kitchen_display", "notify.hall_display"]
    assert (direct.channel, direct.inner_calls) == ("notify.kitchen_display", [])


async def test_a_group_entity_among_several_targets_adds_no_record_of_its_own(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)
    context = Context()

    _send_message(hass, "notify.displays", "notify.tv", context=context)
    _send_message(hass, "notify.kitchen_display", "notify.hall_display", context=context)
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert (record.channel, record.group) == ("notify.displays, notify.tv", None)
    # A call without a group keeps a call to each of its devices, the group entity replaced by its members.
    assert [call.channel for call in record.inner_calls] == [
        "notify.kitchen_display",
        "notify.hall_display",
        "notify.tv",
    ]
    assert [r.name for r in record.recipients] == ["Kitchen display", "Hall display", "TV"]


async def test_a_member_two_groups_reach_is_the_groups_twice(hass: HomeAssistant) -> None:
    for name in ("phone_anna", "phone_ben"):
        hass.services.async_register("notify", name, lambda call: None)

    def group(name: str, *members: str) -> dict:
        return {"platform": "group", "name": name, "services": [{"action": member} for member in members]}

    groups = [
        group("family", "parents", "kids"),
        group("parents", "phone_anna"),
        group("kids", "phone_anna", "phone_ben"),
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    runtime = await _setup(hass)

    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert sorted(call.channel for call in record.inner_calls) == [
        "notify.kids",
        "notify.parents",
        "notify.phone_anna",
        "notify.phone_anna",
        "notify.phone_ben",
    ]


async def test_an_unavailable_entity_the_call_names_is_a_failed_device(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)
    hass.states.async_set("notify.tv", "unavailable", {"friendly_name": "TV"})
    failed = async_capture_events(hass, EVENT_FAILED)

    _send_message(hass, "notify.kitchen_display", "notify.tv")
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)

    record = await _only(runtime)
    assert (record.status, record.counts_as) == (Status.MIXED, Status.FAILED)
    assert [(call.channel, call.failed) for call in record.inner_calls] == [
        ("notify.kitchen_display", False),
        ("notify.tv", True),
    ]
    assert [event.data["id"] for event in failed] == [record.id]


async def test_a_missing_entity_the_call_names_is_a_failed_device(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)

    _send_message(hass, "notify.kitchen_display", "notify.missing")
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert [(call.channel, call.failed) for call in record.inner_calls] == [
        ("notify.kitchen_display", False),
        ("notify.missing", True),
    ]


async def test_an_area_reaches_only_its_available_notify_entities(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    kitchen = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    for name, state in (("display", "unknown"), ("speaker", "unavailable")):
        entry = registry.async_get_or_create("notify", "demo", name, suggested_object_id=f"kitchen_{name}")
        registry.async_update_entity(entry.entity_id, area_id=kitchen.id)
        hass.states.async_set(entry.entity_id, state)
    data = {"area_id": kitchen.id, "message": "Tea"}

    hass.bus.async_fire(EVENT_CALL_SERVICE, {"domain": "notify", "service": "send_message", "service_data": data})
    await hass.async_block_till_done()

    record = await _only(runtime)
    assert (record.channel, record.status) == ("notify.kitchen_display", Status.SENT)


async def test_a_replayed_call_fails_no_entity_absent_today(hass: HomeAssistant) -> None:
    runtime = await _setup(hass)
    _displays(hass)
    token = replayed_origins.set({})
    try:
        _send_message(hass, "notify.kitchen_display", "notify.missing")
        await hass.async_block_till_done()
    finally:
        replayed_origins.reset(token)

    record = await _only(runtime)
    assert (record.status, [call.failed for call in record.inner_calls]) == (Status.SENT, [False, False])


async def test_clear_notification_through_a_group_leaves_out_a_group_of_phones_only(hass: HomeAssistant) -> None:
    for name in ("phone_anna", "phone_ben", "pager"):
        hass.services.async_register("notify", name, lambda call: None)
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

    await _send(hass, "house", "Dinner")
    await _send(hass, "house", "clear_notification")

    clear, dinner = await _records(runtime)
    # The phones get it as a command, so notify.family, which reaches only them, is no call of the record.
    assert [(call.channel, call.group) for call in clear.inner_calls] == [("notify.pager", False)]
    assert [r.id for r in clear.recipients] == ["notify.pager"]
    assert _device_states(dinner) == {
        "notify.family": Status.SENT,
        "notify.pager": Status.SENT,
        "notify.phone_anna": Status.WITHDRAWN,
        "notify.phone_ben": Status.WITHDRAWN,
    }
