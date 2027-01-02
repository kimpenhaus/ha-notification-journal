"""Resolve the target of a notify call into the people and channels it reaches."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_EXCLUDE,
    ENTITY_MATCH_ALL,
    ENTITY_MATCH_NONE,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import target
from homeassistant.helpers.group import expand_entity_ids

from .models import Recipient, RecipientKind, timed_out
from .origin import replayed_origins
from .sources import TARGET_KEYS, as_list

NOTIFY_DOMAIN = "notify"
NOTIFY_SERVICES_KEY = "notify_services"
GROUP_PLATFORM = "group"
MOBILE_APP_DOMAIN = "mobile_app"
PERSON_DOMAIN = "person"
ATTR_USER_ID = "user_id"
ATTR_WEBHOOK_ID = "webhook_id"
ATTR_DEVICE_NAME = "device_name"
ATTR_TARGET = "target"
GROUP_MEMBER_KEYS = ("action", "service")
SEND_MESSAGE = "send_message"
NOTIFY_PREFIX = f"{NOTIFY_DOMAIN}."


def qualify_channel(channel: str) -> str:
    """Return a channel with its domain; older options name a notify action without it."""
    return channel if "." in channel else f"{NOTIFY_DOMAIN}.{channel}"


def excludable_channels(hass: HomeAssistant) -> set[str]:
    """Return what the exclusion list can name: notify actions and entities, media players and voice satellites."""
    services = hass.services.async_services_for_domain(NOTIFY_DOMAIN)
    return {
        *(f"{NOTIFY_DOMAIN}.{service}" for service in services if service != SEND_MESSAGE),
        *hass.states.async_entity_ids((NOTIFY_DOMAIN, "media_player", "assist_satellite")),
    }


def people_by_user(hass: HomeAssistant) -> dict[str, Recipient]:
    """Return the persons that have a user, by its ID."""
    people: dict[str, Recipient] = {}
    for state in hass.states.async_all(PERSON_DOMAIN):
        if user_id := state.attributes.get(ATTR_USER_ID):
            people[user_id] = Recipient(
                kind=RecipientKind.PERSON,
                id=state.entity_id,
                name=state.name,
                picture=state.attributes.get("entity_picture"),
                user_id=user_id,
            )
    return people


def legacy_services(hass: HomeAssistant) -> dict[str, list[Any]]:
    """Return the legacy notify services by integration, those kept in another way left out: a Home Assistant update
    may change this internal (`internals`), and a call is recorded nevertheless."""
    platforms = hass.data.get(NOTIFY_SERVICES_KEY)
    if not isinstance(platforms, dict):
        return {}
    return {platform: services for platform, services in platforms.items() if isinstance(services, list)}


def _read[T](service: Any, attribute: str, kind: type[T]) -> T:
    """Return an attribute of a legacy notify service, empty where it is missing or of another type."""
    value = getattr(service, attribute, None)
    return value if isinstance(value, kind) else kind()


def legacy_group_entries(hass: HomeAssistant, service: str) -> list[tuple[str, dict[str, Any]]] | None:
    """Return the members of a legacy notify group with their configuration, or None if the action is no group."""
    for notify_service in legacy_services(hass).get(GROUP_PLATFORM, ()):
        if _read(notify_service, "_service_name", str) != service:
            continue
        entries = []
        for entry in _read(notify_service, "entities", list):
            if isinstance(entry, dict) and (
                name := next((entry[key] for key in GROUP_MEMBER_KEYS if key in entry), None)
            ):
                entries.append((name, entry))
        return entries
    return None


def legacy_group_members(hass: HomeAssistant, service: str) -> list[str] | None:
    """Return the member actions of a legacy notify group, or None if the action is no group."""
    entries = legacy_group_entries(hass, service)
    return None if entries is None else [name for name, _ in entries]


def member_defaults(
    hass: HomeAssistant, group: str, member: str, seen: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    """Return the data each legacy group on the way from a group to one of its members adds to the member's call,
    the outer group first; empty when the member is not in the group."""
    if group in seen:
        return []
    for name, entry in legacy_group_entries(hass, group) or []:
        own = [entry["data"]] if isinstance(entry.get("data"), dict) else []
        if name == member:
            return own
        if inner := member_defaults(hass, name, member, seen | {group}):
            return own + inner
    return []


def entity_group_members(hass: HomeAssistant, entity_id: str) -> list[str] | None:
    """Return the members of a notify group entity, or None if the entity is no group."""
    state = hass.states.get(entity_id)
    if state is None or state.state == STATE_UNAVAILABLE:
        # Home Assistant does not send to an unavailable group entity, whatever members its restored state names.
        return None
    members = state.attributes.get(ATTR_ENTITY_ID)
    return list(members) if isinstance(members, list | tuple) else None


def entity_group_leaves(hass: HomeAssistant, entity_ids: Iterable[str], excluded: Iterable[str] = ()) -> list[str]:
    """The entities, each group entity (a notify group, a speaker group) replaced by its members, nested ones too, each
    once and in order; those in `excluded` left out with what they reach."""
    found: list[str] = []
    pending, seen = list(reversed(list(entity_ids))), set(excluded)
    while pending:
        if (entity_id := pending.pop()) in seen:
            continue
        seen.add(entity_id)
        if (members := entity_group_members(hass, entity_id)) is not None:
            pending.extend(reversed(members))
        else:
            found.append(entity_id)
    return found


def entity_recipient(hass: HomeAssistant, entity_id: str, kind: RecipientKind) -> Recipient:
    """Return an entity as a recipient, named as Home Assistant shows it."""
    state = hass.states.get(entity_id)
    return Recipient(kind=kind, id=entity_id, name=state.name if state else entity_id)


def _companion_targets(hass: HomeAssistant) -> Iterable[tuple[str, str]]:
    """Yield the Companion app's legacy notify actions, such as mobile_app_phone, with the webhook of each."""
    for notify_service in legacy_services(hass).get(MOBILE_APP_DOMAIN, ()):
        yield from _read(notify_service, "registered_targets", dict).items()


def companion_broadcast(hass: HomeAssistant, service: str, data: dict[str, Any]) -> list[str] | None:
    """Return the legacy actions of the phones, such as mobile_app_phone, that the Companion app's own notify action,
    usually notify, sends a call to: every phone, or those whose webhooks its target names. None for any other
    action."""
    for notify_service in legacy_services(hass).get(MOBILE_APP_DOMAIN, ()):
        if _read(notify_service, "_service_name", str) != service:
            continue
        wanted = as_list(data.get(ATTR_TARGET))
        targets = _read(notify_service, "registered_targets", dict)
        return [target for target, webhook in targets.items() if not wanted or webhook in wanted] or None
    return None


def notify_entity_targets(hass: HomeAssistant, data: dict[str, Any]) -> list[str]:
    """The notify entities a notify.send_message call's data targets, as Home Assistant reads them: `entity_id` as a
    list or a text with commas in any case, `all` as every available notify entity, `none` as none, an old-style group
    as its notify entities, areas and labels resolved, without what `exclude` excludes."""
    try:
        named = cv.comp_entity_ids(data[ATTR_ENTITY_ID]) if data.get(ATTR_ENTITY_ID) is not None else []
    except vol.Invalid:  # only in a replayed or hand-made event: a live call fires its event once validated
        named = []
    if named == ENTITY_MATCH_NONE:
        named = []
    exclude = {CONF_EXCLUDE: data[CONF_EXCLUDE]} if CONF_EXCLUDE in data else {}
    if named == ENTITY_MATCH_ALL:
        excluded = target.async_extract_excluded_entity_ids(
            hass, target.TargetSelection({ATTR_ENTITY_ID: ENTITY_MATCH_ALL, **exclude}), expand_group=True
        )
        return sorted(
            state.entity_id
            for state in hass.states.async_all(NOTIFY_DOMAIN)
            if entity_present(hass, state.entity_id) and state.entity_id not in excluded
        )
    selection = {key: data[key] for key in TARGET_KEYS if key in data and key != ATTR_ENTITY_ID}
    selected = target.async_extract_referenced_entity_ids(
        hass, target.TargetSelection({**selection, ATTR_ENTITY_ID: named, **exclude}), expand_group=True
    )
    explicit = [
        entity_id
        for entity_id in expand_entity_ids(hass, named)
        if entity_id.startswith(NOTIFY_PREFIX) and entity_id in selected.referenced
    ]
    # What an area, floor, label or device selects reaches only the entities that are available, as in Home
    # Assistant; one the call names counts all the same, as a device that failed (`NotifySource._fail_absent`).
    indirect = sorted(
        entity_id
        for entity_id in selected.indirectly_referenced - set(explicit)
        if entity_id.startswith(NOTIFY_PREFIX) and entity_present(hass, entity_id)
    )
    return explicit + indirect


def entity_present(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether an entity exists and is available, which Home Assistant needs to send to it; always while the import
    replays past calls, as their entities' state at the time is not known."""
    if replayed_origins.get() is not None:
        return True
    return (state := hass.states.get(entity_id)) is not None and state.state != STATE_UNAVAILABLE


def companion_phones(hass: HomeAssistant, service: str, data: dict[str, Any]) -> list[str] | None:
    """The legacy actions of the phones, such as notify.mobile_app_phone, that the Companion app's own notify action
    sends a call with this data to; None for any other action."""
    targets = companion_broadcast(hass, service, data)
    return None if targets is None else [f"{NOTIFY_PREFIX}{target}" for target in targets]


def companion_actions(hass: HomeAssistant) -> list[str]:
    """The Companion app's own legacy notify actions, usually notify."""
    services = legacy_services(hass).get(MOBILE_APP_DOMAIN, ())
    return [name for service in services if (name := _read(service, "_service_name", str))]


def companion_channels(hass: HomeAssistant) -> frozenset[str]:
    """Return the legacy notify actions of the Companion app with their domain, such as notify.mobile_app_phone."""
    return frozenset(f"{NOTIFY_DOMAIN}.{target}" for target, _ in _companion_targets(hass))


def push_unconfirmed(hass: HomeAssistant, devices: set[str], error: str) -> bool:
    """Whether an error a call raised is the Companion app's timeout waiting for its push server, for a call that
    reached one of its phones, through its legacy notify action or its notify entity, among any other devices, also
    through a notify group entity."""
    if not timed_out(error):
        return False
    reached = set(entity_group_leaves(hass, devices))
    registry = er.async_get(hass)
    return bool(reached & companion_channels(hass)) or any(
        (entry := registry.async_get(device)) is not None and entry.platform == MOBILE_APP_DOMAIN for device in reached
    )


def mobile_app_entry(hass: HomeAssistant, service: str) -> ConfigEntry | None:
    """Return the Companion app's config entry behind a legacy notify action such as mobile_app_phone."""
    webhook_id = next((webhook for target, webhook in _companion_targets(hass) if target == service), None)
    if webhook_id is None:
        return None
    for entry in hass.config_entries.async_entries(MOBILE_APP_DOMAIN):
        if entry.data.get(ATTR_WEBHOOK_ID) == webhook_id:
            return entry
    return None


def webhook_ids(hass: HomeAssistant) -> set[str]:
    """Return the webhook IDs of the Companion app's phones."""
    return {
        webhook_id
        for entry in hass.config_entries.async_entries(MOBILE_APP_DOMAIN)
        if isinstance(webhook_id := entry.data.get(ATTR_WEBHOOK_ID), str)
    }


def phone_name(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """Return the name of a phone with the Companion app as Home Assistant shows its device, else its own name."""
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        if name := (device.name_by_user or device.name or "").strip():
            return name
    return entry.title.strip()


class RecipientResolver:
    """Turn notify actions and notify entities into recipients; an excluded one, and what it reaches, are none."""

    def __init__(self, hass: HomeAssistant, *, excluded: set[str]) -> None:
        """Bind the resolver to Home Assistant and the actions and entities left out."""
        self._hass = hass
        self._excluded = excluded

    def for_service(self, service: str) -> list[Recipient]:
        """Resolve a legacy notify action such as notify.mobile_app_phone, groups included."""
        return unique_recipients(self._service(service, set(), people_by_user(self._hass)))

    def for_entities(self, entity_ids: Iterable[str]) -> list[Recipient]:
        """Resolve notify entities, groups included."""
        people = people_by_user(self._hass)
        found: list[Recipient] = []
        for entity_id in entity_ids:
            found.extend(self._entity(entity_id, set(), people))
        return unique_recipients(found)

    def _service(self, service: str, seen: set[str], people: dict[str, Recipient]) -> list[Recipient]:
        channel = f"{NOTIFY_DOMAIN}.{service}"
        if service in seen or channel in self._excluded:
            return []
        seen.add(service)
        if (entries := legacy_group_entries(self._hass, service)) is not None:
            found: list[Recipient] = []
            for name, entry in entries:
                if name != SEND_MESSAGE:
                    found.extend(self._service(name, seen, people))
                    continue
                # A member notify.send_message reaches the notify entities its data targets.
                for entity_id in notify_entity_targets(self._hass, entry.get("data") or {}):
                    found.extend(self._entity(entity_id, seen, people))
            return found
        if (phones := companion_phones(self._hass, service, {})) is not None:
            # The Companion app's own action reaches its phones.
            return [r for phone in phones for r in self._service(phone.removeprefix(NOTIFY_PREFIX), seen, people)]
        app = mobile_app_entry(self._hass, service)
        if app and app.data.get(ATTR_USER_ID) in people:
            return [people[app.data[ATTR_USER_ID]]]
        name = (app.data.get(ATTR_DEVICE_NAME) if app else None) or service
        return [Recipient(kind=RecipientKind.CHANNEL, id=channel, name=name.strip())]

    def _entity(self, entity_id: str, seen: set[str], people: dict[str, Recipient]) -> list[Recipient]:
        if entity_id in seen or entity_id in self._excluded:
            return []
        seen.add(entity_id)
        if (members := entity_group_members(self._hass, entity_id)) is not None:
            return [r for member in members for r in self._entity(member, seen, people)]
        entry = er.async_get(self._hass).async_get(entity_id)
        if entry and entry.config_entry_id:
            config_entry = self._hass.config_entries.async_get_entry(entry.config_entry_id)
            user_id = config_entry.data.get(ATTR_USER_ID) if config_entry else None
            if config_entry and config_entry.domain == MOBILE_APP_DOMAIN and user_id in people:
                return [people[user_id]]
        return [entity_recipient(self._hass, entity_id, RecipientKind.ENTITY)]


def unique_recipients(recipients: Iterable[Recipient]) -> list[Recipient]:
    """Return recipients without repeats, in their order."""
    unique: dict[tuple[RecipientKind, str], Recipient] = {}
    for recipient in recipients:
        unique.setdefault((recipient.kind, recipient.id), recipient)
    return list(unique.values())
