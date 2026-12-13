"""The made-up home the tests of what notify calls record run in, with Home Assistant's own notify, notify groups,
group entities and target resolution. Stood in for: the Companion app (it needs a phone), another integration's
action (the pager), the notify entities (on a test integration), the old-style group (a state), and the speakers, the
speaker group and the Telegram bot with its actions."""

import logging
from collections.abc import Callable, Mapping, Sequence
from types import SimpleNamespace
from typing import Any

from homeassistant.components.notify import NotifyEntity
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigSubentryData
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    MockModule,
    MockPlatform,
    mock_config_flow,
    mock_integration,
    mock_platform,
    setup_test_component_platform,
)

from custom_components.notification_journal import RuntimeData
from custom_components.notification_journal.const import CONF_EXCLUDED_CHANNELS, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import Call, NotificationRecord, Recipient, RecipientKind, Status
from custom_components.notification_journal.store import Query

PHONES = {"notify.mobile_app_alex": "Alex's phone", "notify.mobile_app_sam": "Sam's phone"}
"""The action of each person's phone with the Companion app, and the phone's name; the person is the action's last
word, the webhook `webhook-<person>`."""
PAGER = "notify.pager"
"""A notify action of another integration, which raises its errors."""
TAG = {"data": {"tag": "door"}}
GROUPS: dict[str, list[dict]] = {
    "notify.family": [{"action": "mobile_app_alex"}, {"action": "mobile_app_sam"}],
    "notify.kids": [{"action": "mobile_app_sam"}],
    "notify.house": [{"action": "family"}, {"action": "kids"}],
    "notify.together": [{"action": "family"}, {"action": "mobile_app_sam"}],
    "notify.everyone": [{"action": "notify"}],
    "notify.staff": [{"action": "pager"}, {"action": "mobile_app_alex"}],
    "notify.alarm": [{"action": "mobile_app_alex", "data": TAG}],
    "notify.lounge": [{"action": "send_message", "data": {"entity_id": "notify.tv"}}],
}
"""The notify groups (group integration) and their members."""
NOTIFY_ENTITIES: dict[str, dict[str, Any]] = {
    "notify.kitchen_display": {"area": "Downstairs", "labels": ["Screens"]},
    "notify.hall_display": {"area": "Downstairs", "labels": []},
    "notify.tv": {"area": "Downstairs", "labels": ["Screens"], "device": "TV set"},
}
"""The notify entities, with their area, labels and device."""
PHONE_ENTITIES = {"notify.alex_phone": "notify.mobile_app_alex", "notify.sam_phone": "notify.mobile_app_sam"}
"""The notify entity of each phone, with its phone's action; in no area."""
FLOORS = {"Ground floor": ["Downstairs"]}
GROUP_ENTITIES = {
    "notify.displays": ["notify.kitchen_display", "notify.hall_display"],
    "notify.everywhere": ["notify.displays", "notify.tv"],
}
"""The notify group entities and their members."""
OLD_GROUPS = {"group.screens": ["notify.kitchen_display", "light.hall"]}
"""The old-style groups and their members."""
SPEAKERS = {
    "media_player.kitchen": None,
    "media_player.living_room": None,
    "assist_satellite.hall": "Upstairs",
    "assist_satellite.office": "Upstairs",
}
"""The media players and voice satellites, with their area."""
SPEAKER_GROUPS = {"media_player.downstairs": ["media_player.kitchen", "media_player.living_room"]}
"""The speaker groups and their members."""
CHATS = {"notify.telegram_alex": ("Alex", 1001), "notify.telegram_sam": ("Sam", 1002)}
"""The Telegram bot's chats: the notify entity of each, with its name and chat ID."""
FAILED = "Error sending notification to {}"
TIMEOUT = "Timeout sending notification to {}"


def person(phone: str) -> str:
    return phone.removeprefix("notify.mobile_app_")


def device_name(channel: str) -> str:
    """A device as a recipient: a phone, through its action or its notify entity, as its person; anything else
    itself."""
    phone = PHONE_ENTITIES.get(channel, channel)
    return person(phone).title() if phone in PHONES else channel


class _Display(NotifyEntity):
    """A notify entity, which raises the error it is given."""

    _attr_has_entity_name = False

    def __init__(self, entity_id: str, error: str | None, *, available: bool) -> None:
        object_id = entity_id.removeprefix("notify.")
        self._attr_unique_id = object_id
        self._attr_name = object_id.replace("_", " ")
        self._attr_available = available
        self._error = error

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        if self._error:
            raise HomeAssistantError(self._error)


def _push_errors(failing: Mapping[str, str | Sequence[str | None]]) -> Callable[[str], str | None]:
    """The error of a phone's next push: the same for each, or the next of its list."""
    pushes = {phone: list(errors) for phone, errors in failing.items() if not isinstance(errors, str)}

    def error_of(phone: str) -> str | None:
        if phone in pushes:
            return pushes[phone].pop(0) if pushes[phone] else None
        return failing.get(phone)  # a phone without a list of pushes has one error or none

    return error_of


async def _async_forward_notify(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.NOTIFY])


async def _async_setup_phones(hass: HomeAssistant, failing: Mapping[str, Any]) -> None:
    """Alex's and Sam's person, the Companion app's entry of each phone with its notify entity, and the phones
    `notify.notify` reaches; a phone's notify entity raises the error `failing` gives it."""

    async def phone_entity(hass: HomeAssistant, entry: ConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
        error = failing.get(entry.data["entity_id"])
        add([_Display(entry.data["entity_id"], error and error.format(entry.title), available=True)])

    mock_integration(hass, MockModule("mobile_app", async_setup_entry=_async_forward_notify))
    mock_platform(hass, "mobile_app.config_flow")
    mock_platform(hass, "mobile_app.notify", MockPlatform(async_setup_entry=phone_entity))
    targets = {}
    entity_of = {phone: entity_id for entity_id, phone in PHONE_ENTITIES.items()}
    for phone, title in PHONES.items():
        name = person(phone)
        user = await hass.auth.async_create_user(name.title())
        hass.states.async_set(f"person.{name}", "home", {"user_id": user.id, "friendly_name": name.title()})
        phone_entry = MockConfigEntry(
            domain="mobile_app",
            title=title,
            data={"webhook_id": f"webhook-{name}", "user_id": user.id, "action": phone, "entity_id": entity_of[phone]},
        )
        phone_entry.add_to_hass(hass)
        with mock_config_flow("mobile_app", ConfigFlow):
            assert await hass.config_entries.async_setup(phone_entry.entry_id)
        targets[phone.removeprefix("notify.")] = f"webhook-{name}"
    hass.data.setdefault("notify_services", {}).setdefault("mobile_app", []).append(
        SimpleNamespace(registered_targets=targets, _service_name="notify")
    )


async def async_setup_home(
    hass: HomeAssistant,
    *,
    unavailable: Sequence[str] = (),
    failing: Mapping[str, str | Sequence[str | None]] | None = None,
) -> None:
    """Alex and Sam, each with a person and a phone with its action and notify entity; the Companion app's
    `notify.notify` for both; the pager; the notify groups; the notify entities, the group entities and the old-style
    group. The notify entities in `unavailable` are so. `failing` gives an action or notify entity its error: a
    phone's action logs it as the Companion app does, with the phone's name for `{}`, for every push or, given a list,
    for each push in turn (`None` for one that arrives); the pager and a notify entity raise it."""
    failing = failing or {}
    assert set(unavailable) <= set(NOTIFY_ENTITIES), "only a notify entity is made unavailable"
    assert set(failing) <= {*PHONES, *PHONE_ENTITIES, PAGER, *NOTIFY_ENTITIES}, "an error the home cannot raise"
    assert all(isinstance(failing[c], str) for c in failing if c not in PHONES), "only a phone fails push by push"
    error_of = _push_errors(failing)

    def companion(*phones: str) -> Callable[[ServiceCall], None]:
        """A phone's action, which replaces any `target` with its phone, or notify.notify for the phones its `target`
        names (all without one)."""

        def send(call: ServiceCall) -> None:
            target = call.data.get("target") if len(phones) > 1 else None
            for phone in phones:
                if (not target or f"webhook-{person(phone)}" in target) and (error := error_of(phone)):
                    logging.getLogger(MOBILE_APP_LOGGER).error(error.format(PHONES[phone]))

        return send

    def pager(call: ServiceCall) -> None:
        if PAGER in failing:
            raise HomeAssistantError(failing[PAGER])

    for phone in PHONES:
        hass.services.async_register("notify", phone.removeprefix("notify."), companion(phone))
    hass.services.async_register("notify", "notify", companion(*PHONES))
    hass.services.async_register("notify", PAGER.removeprefix("notify."), pager)
    groups = [
        {"platform": "group", "name": group.removeprefix("notify."), "services": members}
        for group, members in GROUPS.items()
    ]
    assert await async_setup_component(hass, "notify", {"notify": groups})
    await _async_setup_phones(hass, failing)
    mock_integration(hass, MockModule("test", async_setup_entry=_async_forward_notify))
    mock_platform(hass, "test.config_flow")
    entities = [_Display(e, failing.get(e), available=e not in unavailable) for e in NOTIFY_ENTITIES]
    setup_test_component_platform(hass, "notify", entities, from_config_entry=True)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    with mock_config_flow("test", ConfigFlow):
        assert await hass.config_entries.async_setup(entry.entry_id)
    floors = {
        area: fr.async_get(hass).async_create(floor).floor_id for floor, areas in FLOORS.items() for area in areas
    }
    for entity_id, where in NOTIFY_ENTITIES.items():
        area = ar.async_get(hass).async_get_area_by_name(where["area"]) or ar.async_get(hass).async_create(
            where["area"], floor_id=floors.get(where["area"])
        )
        labels = lr.async_get(hass)
        label_ids = {(labels.async_get_label_by_name(n) or labels.async_create(n)).label_id for n in where["labels"]}
        device = where.get("device") and dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={("test", where["device"])}, name=where["device"]
        )
        er.async_get(hass).async_update_entity(
            entity_id, area_id=area.id, labels=label_ids, device_id=device.id if device else None
        )
    for entity_id, members in GROUP_ENTITIES.items():
        name = entity_id.removeprefix("notify.")
        group = MockConfigEntry(
            domain="group",
            title=name,
            options={"group_type": "notify", "name": name, "entities": members, "hide_members": False},
        )
        group.add_to_hass(hass)
        assert await hass.config_entries.async_setup(group.entry_id)
    for entity_id, members in OLD_GROUPS.items():
        hass.states.async_set(entity_id, "on", {"entity_id": members})
    await hass.async_block_till_done()


def setup_speakers_and_chats(hass: HomeAssistant) -> None:
    """The speakers, the speaker group and the Telegram bot with its chats, which the examples of the page get; apart
    from `async_setup_home`, as the chats' notify entities would be among `entity_id: all` of the combinations."""
    for action in ("tts.speak", "assist_satellite.announce"):
        hass.services.async_register(*action.split("."), lambda call: None)
    for entity_id, area in SPEAKERS.items():
        domain, object_id = entity_id.split(".")
        entry = er.async_get(hass).async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
        if area:
            area_id = (ar.async_get(hass).async_get_area_by_name(area) or ar.async_get(hass).async_create(area)).id
            er.async_get(hass).async_update_entity(entry.entity_id, area_id=area_id)
        hass.states.async_set(entity_id, "idle")
    for entity_id, members in SPEAKER_GROUPS.items():
        hass.states.async_set(entity_id, "idle", {"entity_id": members})
    hass.services.async_register("telegram_bot", "send_message", lambda call: None)
    bot = MockConfigEntry(
        domain="telegram_bot",
        subentries_data=[
            ConfigSubentryData(
                data={"chat_id": chat_id}, subentry_type="allowed_chat_ids", title=name, unique_id=str(chat_id)
            )
            for name, chat_id in CHATS.values()
        ],
    )
    bot.add_to_hass(hass)
    chats = {subentry.data["chat_id"]: subentry.subentry_id for subentry in bot.subentries.values()}
    for entity_id, (name, chat_id) in CHATS.items():
        er.async_get(hass).async_get_or_create(
            "notify",
            "telegram_bot",
            f"bot_{chat_id}",
            config_entry=bot,
            config_subentry_id=chats[chat_id],
            suggested_object_id=entity_id.removeprefix("notify."),
        )
        hass.states.async_set(entity_id, "unknown", {"friendly_name": name})


async def async_setup_journal(hass: HomeAssistant, skipped: Sequence[str] = ()) -> RuntimeData:
    """The journal, with the channels in `skipped` under *Do not record*."""
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, CONF_EXCLUDED_CHANNELS: list(skipped)})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def async_records(hass: HomeAssistant, runtime: RuntimeData) -> list[NotificationRecord]:
    """The notifications recorded so far, oldest first."""
    await runtime.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)
    await runtime.store.async_flush()
    return (await runtime.store.async_query(Query(newest_first=False))).records


def ending(call: Call) -> str:
    """How a call under a group ended, as the page notes it."""
    return "" if call.state is Status.SENT else f" ({call.state})"


def recipient_name(recipient: Recipient) -> str:
    """A person by name, anything else by its ID."""
    return recipient.name if recipient.kind is RecipientKind.PERSON else recipient.id


def target_of(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, Any]:
    """The data of a notify action, the areas, floors, labels and devices of its target given by name, also in
    `exclude`."""
    ids = {
        "area": lambda name: ar.async_get(hass).async_get_area_by_name(name).id,
        "floor": lambda name: fr.async_get(hass).async_get_floor_by_name(name).floor_id,
        "label": lambda name: lr.async_get(hass).async_get_label_by_name(name).label_id,
        "device": lambda name: dr.async_get(hass).async_get_devices(identifiers={("test", name)})[0].id,
    }
    resolved: dict[str, Any] = {}
    for key, value in data.items():
        if key in ids:
            resolved[f"{key}_id"] = ids[key](value)
        else:
            resolved[key] = target_of(hass, value) if key == "exclude" else value
    return resolved


async def async_action(hass: HomeAssistant, action: str, message: str = "Dinner", **data: Any) -> None:
    """A notify action as Home Assistant runs it, its data as `target_of` takes it."""
    domain, service = action.split(".")
    await hass.services.async_call(domain, service, {"message": message, **target_of(hass, data)}, blocking=True)
    await hass.async_block_till_done()


async def async_run_automation(hass: HomeAssistant, *calls: tuple[str, dict[str, Any]], with_id: bool = True) -> None:
    """An automation, `with_id` or without `id`, that makes the calls (action, data as `target_of` takes it) one after
    the other."""
    steps = [{"action": action, "data": {"message": "Dinner", **target_of(hass, data)}} for action, data in calls]
    automation = {
        **({"id": "dinner"} if with_id else {}),
        "alias": "Dinner",
        "triggers": {"trigger": "event", "event_type": "go"},
        "actions": steps,
    }
    assert await async_setup_component(hass, "automation", {"automation": [automation]})
    hass.bus.async_fire("go")
    await hass.async_block_till_done()


async def async_start_automations(
    hass: HomeAssistant, *automations: dict[str, Any], late: bool = False, start: bool = True
) -> None:
    """Set up the automations and, `start`, start them at once, by the event `go`, or, `late`, by a state change, whose
    calls reach the listeners only after the automations made them; each gets its trigger from here."""
    trigger = (
        {"trigger": "state", "entity_id": "binary_sensor.door", "to": "on"}
        if late
        else {"trigger": "event", "event_type": "go"}
    )
    hass.states.async_set("binary_sensor.door", "off")
    configs = [{**automation, "triggers": trigger} for automation in automations]
    assert await async_setup_component(hass, "automation", {"automation": configs})
    await hass.async_block_till_done()
    if not start:
        return
    if late:
        hass.states.async_set("binary_sensor.door", "on")
    else:
        hass.bus.async_fire("go")
