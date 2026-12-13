"""Tests of sending any notification again to targets an administrator picks."""

from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.notification_journal import RuntimeData, send
from custom_components.notification_journal.const import CONF_EXCLUDED_CHANNELS, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.models import NotificationRecord, OriginKind, Status
from custom_components.notification_journal.store import Query

COMPANION = frozenset({"notify.mobile_app_anna", "notify.mobile_app_ben"})


def _service(hass: HomeAssistant, domain: str, name: str, error: str | None = None) -> list[dict]:
    """An action that records what it received, and fails with the error if one is given."""
    received: list[dict] = []

    async def handle(call: ServiceCall) -> None:
        received.append(dict(call.data))
        if error:
            raise HomeAssistantError(error)

    hass.services.async_register(domain, name, handle)
    return received


async def _setup(hass: HomeAssistant, **options: object) -> RuntimeData:
    hass.states.async_set("notify.kitchen_display", "unknown", {"friendly_name": "Kitchen display"})
    hass.states.async_set("media_player.kitchen", "idle", {"friendly_name": "Kitchen speaker"})
    hass.states.async_set("assist_satellite.office", "idle", {"friendly_name": "Office satellite"})
    hass.states.async_set("tts.cloud", "unknown", {"friendly_name": "Cloud"})
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, **options})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry.runtime_data


async def _records(hass: HomeAssistant, runtime: RuntimeData) -> list[NotificationRecord]:
    await hass.async_block_till_done()
    await runtime.store.async_flush()
    return (await runtime.store.async_query(Query(newest_first=False, limit=1000))).records


async def _send(client, record_id: str, *targets: dict) -> dict:
    await client.send_json_auto_id({"type": f"{DOMAIN}/send", "record_id": record_id, "targets": list(targets)})
    return await client.receive_json()


async def _companion_notification(hass: HomeAssistant, runtime: RuntimeData) -> NotificationRecord:
    data = {"message": "Door open", "title": "Door", "data": {"tag": "door", "actions": [{"action": "OPEN"}]}}
    await hass.services.async_call("notify", "mobile_app_anna", data, blocking=True)
    [record] = await _records(hass, runtime)
    return record


async def test_a_sent_notification_goes_again_to_a_notify_entity_with_title_and_message(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    sent = _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    with patch.object(send, "companion_channels", return_value=COMPANION):
        original = await _companion_notification(hass, runtime)

        result = await _send(
            await hass_ws_client(hass), original.id, {"kind": "notify_entity", "entity_id": "notify.kitchen_display"}
        )

    assert result["success"], result
    assert sent == [{"message": "Door open", "title": "Door", "entity_id": "notify.kitchen_display"}]
    _, again = await _records(hass, runtime)
    assert (again.resent_from, again.origin.kind, again.status) == (original.id, OriginKind.USER, Status.SENT)


async def test_the_companion_app_gets_image_buttons_and_tag_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    ben = _service(hass, "notify", "mobile_app_ben")
    family = _service(hass, "notify", "family")
    runtime = await _setup(hass)
    with patch.object(send, "companion_channels", return_value=COMPANION):
        original = await _companion_notification(hass, runtime)

        result = await _send(
            await hass_ws_client(hass),
            original.id,
            {"kind": "notify_action", "service": "mobile_app_ben"},
            {"kind": "notify_action", "service": "family"},
        )

    assert result["success"], result
    assert ben == [{"message": "Door open", "title": "Door", "data": {"tag": "door", "actions": [{"action": "OPEN"}]}}]
    assert family == [{"message": "Door open", "title": "Door"}]


async def test_a_speaker_and_a_satellite_get_the_message(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    speak = _service(hass, "tts", "speak")
    announce = _service(hass, "assist_satellite", "announce")
    runtime = await _setup(hass)
    original = await _companion_notification(hass, runtime)

    result = await _send(
        await hass_ws_client(hass),
        original.id,
        {"kind": "speak", "engine": "tts.cloud", "entity_id": "media_player.kitchen"},
        {"kind": "announce", "entity_id": "assist_satellite.office"},
    )

    assert result["success"], result
    speaker = {"entity_id": "tts.cloud", "media_player_entity_id": "media_player.kitchen", "message": "Door open"}
    assert speak == [speaker]
    assert announce == [{"entity_id": "assist_satellite.office", "message": "Door open"}]
    records = await _records(hass, runtime)
    assert [(record.source, record.resent_from) for record in records[1:]] == [
        ("speech", original.id),
        ("speech", original.id),
    ]


async def test_a_spoken_notification_is_sent_as_its_text(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    display = _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    data = {"message": "TTS", "data": {"tts_text": "Dinner is ready"}}
    await hass.services.async_call("notify", "mobile_app_anna", data, blocking=True)
    [original] = await _records(hass, runtime)

    result = await _send(
        await hass_ws_client(hass), original.id, {"kind": "notify_entity", "entity_id": "notify.kitchen_display"}
    )

    assert result["success"], result
    assert display[0]["message"] == "Dinner is ready"


async def test_a_target_that_fails_fails_its_notification(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "broken", error="Push server unreachable")
    runtime = await _setup(hass)
    original = await _companion_notification(hass, runtime)

    _service(hass, "notify", "mobile_app_ben")
    targets = [{"kind": "notify_action", "service": "broken"}, {"kind": "notify_action", "service": "mobile_app_ben"}]

    result = await _send(await hass_ws_client(hass), original.id, *targets)

    assert result["result"] == {"errors": ["Push server unreachable", None]}
    statuses = {record.channel: (record.status, record.error) for record in (await _records(hass, runtime))[1:]}
    assert statuses == {
        "notify.broken": (Status.FAILED, "Push server unreachable"),
        "notify.mobile_app_ben": (Status.SENT, None),
    }


async def test_only_administrators_send(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_read_only_access_token: str
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    display = _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    original = await _companion_notification(hass, runtime)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    result = await _send(client, original.id, {"kind": "notify_entity", "entity_id": "notify.kitchen_display"})
    await client.send_json_auto_id({"type": f"{DOMAIN}/targets"})
    listed = await client.receive_json()

    assert (result["error"]["code"], listed["error"]["code"]) == ("unauthorized", "unauthorized")
    assert display == []


async def test_the_targets_are_listed_by_kind(hass: HomeAssistant, hass_ws_client: WebSocketGenerator) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "send_message")
    _service(hass, "notify", "persistent_notification")
    await _setup(hass)
    client = await hass_ws_client(hass)

    with patch.object(send, "companion_channels", return_value=COMPANION):
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets"})
        result = (await client.receive_json())["result"]

    assert result["same_medium"] is False
    assert result["notify_entity"] == [{"entity_id": "notify.kitchen_display", "name": "Kitchen display"}]
    assert result["notify_action"] == [
        {"service": "mobile_app_anna", "name": "mobile_app_anna", "companion": True, "broadcast": False}
    ]
    assert result["engines"] == [{"entity_id": "tts.cloud", "name": "Cloud"}]
    assert result["speak"] == [{"entity_id": "media_player.kitchen", "name": "Kitchen speaker"}]
    assert result["announce"] == [{"entity_id": "assist_satellite.office", "name": "Office satellite"}]


async def test_a_phone_is_listed_once_by_its_companion_action_named_like_its_device(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "mobile_app_ben")
    await _setup(hass)
    anna = MockConfigEntry(domain="mobile_app", title="alaska", data={"device_id": "phone-1"})
    ben = MockConfigEntry(domain="mobile_app", title="Ben's phone ", data={"device_id": "phone-2"})
    anna.add_to_hass(hass)
    ben.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=anna.entry_id, identifiers={("mobile_app", "phone-1")}, name="alaska"
    )
    devices.async_update_device(device.id, name_by_user="Anna's phone")
    er.async_get(hass).async_get_or_create(
        "notify", "mobile_app", "phone-1", config_entry=anna, device_id=device.id, suggested_object_id="anna"
    )
    hass.states.async_set("notify.anna", "unknown", {"friendly_name": "Anna's phone"})
    entries = {"mobile_app_anna": anna, "mobile_app_ben": ben}
    client = await hass_ws_client(hass)

    with (
        patch.object(send, "companion_channels", return_value=COMPANION),
        patch.object(send, "mobile_app_entry", side_effect=lambda _, service: entries[service]),
    ):
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets"})
        result = (await client.receive_json())["result"]

    assert result["notify_action"] == [
        {"service": "mobile_app_anna", "name": "Anna's phone", "companion": True, "broadcast": False},
        {"service": "mobile_app_ben", "name": "Ben's phone", "companion": True, "broadcast": False},
    ]
    assert result["notify_entity"] == [{"entity_id": "notify.kitchen_display", "name": "Kitchen display"}]


async def test_the_targets_name_where_the_notification_went_first(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    anna = MockConfigEntry(domain="mobile_app", title="Anna's phone", data={"device_id": "phone-1"})
    anna.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "notify", "mobile_app", "phone-1", config_entry=anna, suggested_object_id="anna"
    )
    hass.states.async_set("notify.anna", "unknown", {"friendly_name": "Anna's phone"})
    entities = ["notify.anna", "notify.kitchen_display"]
    await hass.services.async_call(
        "notify", "send_message", {"message": "Dinner", "entity_id": entities}, blocking=True
    )
    [dinner] = await _records(hass, runtime)
    client = await hass_ws_client(hass)

    with (
        patch.object(send, "companion_channels", return_value=COMPANION),
        patch.object(
            send, "mobile_app_entry", side_effect=lambda _, service: anna if service == "mobile_app_anna" else None
        ),
    ):
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": dinner.id})
        result = (await client.receive_json())["result"]

    assert result["original"] == ["notify_action mobile_app_anna", "notify_entity notify.kitchen_display"]


async def test_a_group_counts_as_original_without_its_members(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "phone_anna")
    _service(hass, "notify", "phone_ben")
    group = {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}, {"action": "phone_ben"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [dinner] = await _records(hass, runtime)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": dinner.id})
    result = (await client.receive_json())["result"]

    assert result["original"] == ["notify_action family"]


async def test_a_group_entity_counts_as_original_without_its_members(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    for entity_id, name in (("notify.anna", "Anna's phone"), ("notify.ben", "Ben's phone")):
        hass.states.async_set(entity_id, "unknown", {"friendly_name": name})
    hass.states.async_set(
        "notify.family", "unknown", {"friendly_name": "Family", "entity_id": ["notify.anna", "notify.ben"]}
    )
    everyone = {"friendly_name": "Everyone", "entity_id": ["notify.family", "notify.kitchen_display"]}
    hass.states.async_set("notify.everyone", "unknown", everyone)
    for entity_ids in (
        ["notify.family"],
        ["notify.family", "notify.kitchen_display"],
        ["notify.everyone", "notify.family"],
    ):
        await hass.services.async_call(
            "notify", "send_message", {"message": "Dinner", "entity_id": entity_ids}, blocking=True
        )
    alone, among_others, with_its_parent = await _records(hass, runtime)
    client = await hass_ws_client(hass)

    async def original(record: NotificationRecord) -> list[str]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": record.id})
        return (await client.receive_json())["result"]["original"]

    assert await original(alone) == ["notify_entity notify.family"]
    assert await original(among_others) == ["notify_entity notify.family", "notify_entity notify.kitchen_display"]
    assert await original(with_its_parent) == ["notify_entity notify.everyone"]
    # Once the group entity is gone, its members count instead.
    hass.states.async_remove("notify.family")
    assert await original(among_others) == [
        "notify_entity notify.anna",
        "notify_entity notify.ben",
        "notify_entity notify.kitchen_display",
    ]


async def test_a_target_not_recorded_still_counts_as_original(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "send_message")
    runtime = await _setup(hass, **{CONF_EXCLUDED_CHANNELS: ["notify.kitchen_display"]})
    for entity_id, name in (("notify.anna", "Anna's phone"), ("notify.ben", "Ben's phone")):
        hass.states.async_set(entity_id, "unknown", {"friendly_name": name})
    data = {"message": "Dinner", "entity_id": ["notify.anna", "notify.ben", "notify.kitchen_display"]}
    await hass.services.async_call("notify", "send_message", data, blocking=True)
    [dinner] = await _records(hass, runtime)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": dinner.id})
    result = (await client.receive_json())["result"]

    assert result["original"] == [
        "notify_entity notify.anna",
        "notify_entity notify.ben",
        "notify_entity notify.kitchen_display",
    ]


async def test_each_group_lists_the_targets_it_sends_to(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "mobile_app_ben")
    _service(hass, "notify", "send_message")
    groups = [
        {
            "platform": "group",
            "name": "family",
            "services": [{"action": "mobile_app_anna"}, {"action": "mobile_app_ben"}],
        },
        {
            "platform": "group",
            "name": "everyone",
            "services": [
                {"action": "family"},
                {"action": "send_message", "data": {"entity_id": "notify.kitchen_display"}},
            ],
        },
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    await _setup(hass)
    anna = MockConfigEntry(domain="mobile_app", title="Anna's phone", data={"device_id": "phone-1"})
    anna.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "notify", "mobile_app", "phone-1", config_entry=anna, suggested_object_id="anna"
    )
    hass.states.async_set("notify.anna", "unknown", {"friendly_name": "Anna's phone"})
    upstairs = {"friendly_name": "Upstairs", "entity_id": ["notify.anna", "notify.kitchen_display", "notify.gone"]}
    hass.states.async_set("notify.upstairs", "unknown", upstairs)
    client = await hass_ws_client(hass)

    with (
        patch.object(send, "companion_channels", return_value=COMPANION),
        patch.object(
            send, "mobile_app_entry", side_effect=lambda _, service: anna if service == "mobile_app_anna" else None
        ),
    ):
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets"})
        result = (await client.receive_json())["result"]

    assert result["members"] == {
        "notify_action everyone": ["notify_action family", "notify_entity notify.kitchen_display"],
        "notify_action family": ["notify_action mobile_app_anna", "notify_action mobile_app_ben"],
        "notify_entity notify.upstairs": ["notify_action mobile_app_anna", "notify_entity notify.kitchen_display"],
    }


async def _targets(client, record_id: str | None = None) -> dict:
    await client.send_json_auto_id({"type": f"{DOMAIN}/targets", **({"record_id": record_id} if record_id else {})})
    return (await client.receive_json())["result"]


def _phones(hass: HomeAssistant) -> None:
    """Anna's and Ben's phones with the Companion app, and its own action notify that sends to them."""
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "mobile_app_ben")
    _service(hass, "notify", "notify")
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(
            registered_targets={"mobile_app_anna": "webhook-anna", "mobile_app_ben": "webhook-ben"},
            _service_name="notify",
        )
    )


async def test_the_companion_apps_own_action_counts_as_the_phones_it_reached(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phones(hass)
    groups = [
        {"platform": "group", "name": "all_phones", "services": [{"action": "notify"}]},
        {
            "platform": "group",
            "name": "annas",
            "services": [{"action": "notify", "data": {"target": ["webhook-anna"]}}],
        },
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    data = {"message": "Door open", "data": {"tag": "door"}}
    await hass.services.async_call("notify", "notify", data, blocking=True)
    await hass.services.async_call("notify", "notify", {**data, "target": ["webhook-anna"]}, blocking=True)
    await hass.services.async_call("notify", "all_phones", data, blocking=True)
    to_all, to_anna, through_group = await _records(hass, runtime)
    client = await hass_ws_client(hass)

    everyone = await _targets(client, to_all.id)
    anna = await _targets(client, to_anna.id)
    group_call = await _targets(client, through_group.id)

    phones = ["notify_action mobile_app_anna", "notify_action mobile_app_ben"]
    assert {"service": "notify", "name": "notify", "companion": False, "broadcast": True} in everyone["notify_action"]
    assert everyone["members"] == {"notify_action all_phones": phones, "notify_action annas": phones[:1]}
    assert anna["members"] == everyone["members"]
    assert (everyone["original"], anna["original"]) == (phones, phones[:1])
    assert group_call["original"] == ["notify_action all_phones"]


async def test_the_phones_a_companion_broadcast_reached_stay_original_when_phones_change(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _phones(hass)
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "notify", {"message": "Door open"}, blocking=True)
    await hass.services.async_call(
        "notify", "notify", {"message": "Door open", "target": "webhook-anna"}, blocking=True
    )
    to_all, to_anna = await _records(hass, runtime)
    hass.services.async_remove("notify", "mobile_app_anna")
    _service(hass, "notify", "mobile_app_carl")
    [broadcast] = hass.data["notify_services"]["mobile_app"]
    broadcast.registered_targets = {"mobile_app_ben": "webhook-ben", "mobile_app_carl": "webhook-carl"}
    client = await hass_ws_client(hass)

    assert (await _targets(client, to_all.id))["original"] == ["notify_action mobile_app_ben"]
    assert (await _targets(client, to_anna.id))["original"] == []


async def test_a_member_counts_as_what_its_group_names_while_it_is_a_target(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    _service(hass, "notify", "send_message")
    _service(hass, "notify", "kitchen")
    members = [
        {"action": "kitchen"},
        {"action": "send_message", "data": {"entity_id": ["notify.anna", "notify.hallway", "notify.cellar"]}},
    ]
    group = {"platform": "group", "name": "family", "services": members}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    await _setup(hass)
    anna = MockConfigEntry(domain="mobile_app", title="Anna's phone", data={"device_id": "phone-1"})
    anna.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "notify", "mobile_app", "phone-1", config_entry=anna, suggested_object_id="anna"
    )
    hass.states.async_set("notify.anna", "unknown", {"friendly_name": "Anna's phone"})
    hass.states.async_set("notify.kitchen", "unknown", {"friendly_name": "Kitchen"})
    hass.states.async_set("notify.hallway", "unavailable", {"friendly_name": "Hallway"})
    hass.services.async_remove("notify", "kitchen")
    client = await hass_ws_client(hass)

    with (
        patch.object(send, "companion_channels", return_value=COMPANION),
        patch.object(
            send, "mobile_app_entry", side_effect=lambda _, service: anna if service == "mobile_app_anna" else None
        ),
    ):
        result = await _targets(client)

    # The action kitchen is gone, not the entity of that name; the hallway is unavailable, the cellar unknown.
    assert result["members"] == {"notify_action family": ["notify_action mobile_app_anna"]}


async def test_a_group_within_a_group_counts_as_original_through_the_outer_one(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "phone_anna")
    _service(hass, "notify", "phone_ben")
    groups = [
        {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}]},
        {"platform": "group", "name": "everyone", "services": [{"action": "family"}, {"action": "phone_ben"}]},
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "everyone", {"message": "Dinner"}, blocking=True)
    [dinner] = await _records(hass, runtime)

    result = await _targets(await hass_ws_client(hass), dinner.id)

    assert result["original"] == ["notify_action everyone"]


async def test_a_member_that_left_its_group_counts_as_original_on_its_own(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    for entity_id, name in (("notify.anna", "Anna's phone"), ("notify.ben", "Ben's phone")):
        hass.states.async_set(entity_id, "unknown", {"friendly_name": name})
    family = {"friendly_name": "Family", "entity_id": ["notify.anna", "notify.ben"]}
    hass.states.async_set("notify.family", "unknown", family)
    await hass.services.async_call(
        "notify", "send_message", {"message": "Dinner", "entity_id": "notify.family"}, blocking=True
    )
    [dinner] = await _records(hass, runtime)
    hass.states.async_set("notify.family", "unknown", {**family, "entity_id": ["notify.anna"]})

    result = await _targets(await hass_ws_client(hass), dinner.id)

    assert result["original"] == ["notify_entity notify.ben", "notify_entity notify.family"]


async def test_of_groups_that_send_to_each_other_the_first_by_key_counts_as_original(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    hass.states.async_set(
        "notify.upstairs", "unknown", {"friendly_name": "Upstairs", "entity_id": ["notify.downstairs"]}
    )
    downstairs = {"friendly_name": "Downstairs", "entity_id": ["notify.upstairs", "notify.kitchen_display"]}
    hass.states.async_set("notify.downstairs", "unknown", downstairs)
    data = {"message": "Dinner", "entity_id": ["notify.upstairs", "notify.downstairs"]}
    await hass.services.async_call("notify", "send_message", data, blocking=True)
    [dinner] = await _records(hass, runtime)

    result = await _targets(await hass_ws_client(hass), dinner.id)

    assert result["original"] == ["notify_entity notify.downstairs"]
    assert result["members"] == {
        "notify_entity notify.downstairs": ["notify_entity notify.upstairs", "notify_entity notify.kitchen_display"],
        "notify_entity notify.upstairs": ["notify_entity notify.downstairs"],
    }


async def test_a_legacy_group_and_a_group_entity_of_one_name_keep_their_own_members(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "phone_anna")
    _service(hass, "notify", "send_message")
    group = {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    hass.states.async_set(
        "notify.family", "unknown", {"friendly_name": "Family", "entity_id": ["notify.kitchen_display"]}
    )
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [dinner] = await _records(hass, runtime)

    result = await _targets(await hass_ws_client(hass), dinner.id)

    assert result["members"] == {
        "notify_action family": ["notify_action phone_anna"],
        "notify_entity notify.family": ["notify_entity notify.kitchen_display"],
    }
    assert result["original"] == ["notify_action family", "notify_entity notify.family"]


async def test_the_members_count_once_their_group_is_gone(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "phone_anna")
    _service(hass, "notify", "phone_ben")
    group = {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}, {"action": "phone_ben"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True)
    [dinner] = await _records(hass, runtime)
    hass.services.async_remove("notify", "family")
    client = await hass_ws_client(hass)

    await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": dinner.id})
    result = (await client.receive_json())["result"]

    assert result["original"] == ["notify_action phone_anna", "notify_action phone_ben"]


async def test_the_targets_say_whether_the_companion_app_gets_the_data(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    runtime = await _setup(hass)
    client = await hass_ws_client(hass)
    with patch.object(send, "companion_channels", return_value=COMPANION):
        original = await _companion_notification(hass, runtime)
        await client.send_json_auto_id({"type": f"{DOMAIN}/targets", "record_id": original.id})
        result = (await client.receive_json())["result"]

    assert result["same_medium"] is True


async def test_the_bell_and_send_message_are_no_targets(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "mobile_app_anna")
    bell = _service(hass, "notify", "persistent_notification")
    runtime = await _setup(hass)
    original = await _companion_notification(hass, runtime)

    result = await _send(
        await hass_ws_client(hass), original.id, {"kind": "notify_action", "service": "persistent_notification"}
    )

    assert result["error"]["code"] == "invalid_format"
    assert bell == []


async def test_a_command_to_the_companion_app_is_not_sent_again(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    _service(hass, "notify", "telegram")
    display = _service(hass, "notify", "send_message")
    runtime = await _setup(hass)
    await hass.services.async_call("notify", "telegram", {"message": "clear_notification"}, blocking=True)
    [original] = await _records(hass, runtime)

    result = await _send(
        await hass_ws_client(hass), original.id, {"kind": "notify_entity", "entity_id": "notify.kitchen_display"}
    )

    assert result["error"]["code"] == "not_supported"
    assert display == []


async def test_the_companion_apps_own_action_keeps_the_data_and_its_target(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets={"mobile_app_anna": "webhook-anna"}, _service_name="notify")
    )
    received = _service(hass, "notify", "notify")
    runtime = await _setup(hass)
    data = {"message": "Door open", "target": ["webhook-anna"], "data": {"tag": "door"}}
    await hass.services.async_call("notify", "notify", data, blocking=True)
    [original] = await _records(hass, runtime)

    result = await _send(await hass_ws_client(hass), original.id, {"kind": "notify_action", "service": "notify"})

    assert result["success"], result
    assert received[1] == data
