"""Send a recorded notification again to targets an administrator picks: notify entities and actions, text-to-speech
on media players, announcements on voice satellites."""

from __future__ import annotations

from collections.abc import Collection
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .models import CHANNEL_SEPARATOR, NotificationRecord
from .recipients import (
    NOTIFY_DOMAIN,
    NOTIFY_PREFIX,
    SEND_MESSAGE,
    companion_actions,
    companion_channels,
    companion_phones,
    entity_group_members,
    legacy_group_entries,
    mobile_app_entry,
    notify_entity_targets,
    phone_name,
)
from .sources import ATTR_MESSAGE, ATTR_TITLE
from .sources.speech import ATTR_MEDIA_PLAYERS, MEDIA_PLAYER_DOMAIN, SATELLITE_DOMAIN, TTS_DOMAIN

NOTIFY_ENTITY = "notify_entity"
NOTIFY_ACTION = "notify_action"
SPEAK = "speak"
ANNOUNCE = "announce"
NOT_A_TARGET = {SEND_MESSAGE, "persistent_notification"}
"""Notify actions that are no target of their own: send_message takes entities, the bell is not a medium to pick."""

TARGET = vol.Any(
    {vol.Required("kind"): NOTIFY_ENTITY, vol.Required("entity_id"): cv.entity_domain(NOTIFY_DOMAIN)},
    {vol.Required("kind"): NOTIFY_ACTION, vol.Required("service"): vol.All(cv.slug, vol.NotIn(NOT_A_TARGET))},
    {
        vol.Required("kind"): SPEAK,
        vol.Required("engine"): cv.entity_domain(TTS_DOMAIN),
        vol.Required("entity_id"): cv.entity_domain(MEDIA_PLAYER_DOMAIN),
    },
    {vol.Required("kind"): ANNOUNCE, vol.Required("entity_id"): cv.entity_domain(SATELLITE_DOMAIN)},
)


@dataclass(frozen=True, slots=True)
class SendCall:
    """One action call that sends a notification to one target."""

    domain: str
    service: str
    data: dict[str, Any]


def targets(hass: HomeAssistant, record: NotificationRecord | None) -> dict[str, Any]:
    """What a notification can be sent to, by kind, each named as Home Assistant shows it, the members of each group
    among them, and whether the Companion app's actions get the notification's data too. A phone with the Companion
    app's action is listed once, by that action: its notify entity sends only title and message."""
    companion = companion_channels(hass)
    services = [
        service for service in hass.services.async_services_for_domain(NOTIFY_DOMAIN) if service not in NOT_A_TARGET
    ]
    phones = {
        service: mobile_app_entry(hass, service) for service in services if f"{NOTIFY_DOMAIN}.{service}" in companion
    }
    registry = er.async_get(hass)
    entities_of = {
        service: {entity.entity_id for entity in er.async_entries_for_config_entry(registry, entry.entry_id)}
        for service, entry in phones.items()
        if entry
    }
    phone_entities = set().union(*entities_of.values())
    broadcasts = set(companion_actions(hass))
    actions = [_action(hass, service, phones, broadcasts) for service in services]
    found: dict[str, Any] = {
        NOTIFY_ENTITY: _entities(hass, NOTIFY_DOMAIN, phone_entities),
        NOTIFY_ACTION: sorted(actions, key=lambda action: action["name"].casefold()),
        "engines": _entities(hass, TTS_DOMAIN),
        SPEAK: _entities(hass, MEDIA_PLAYER_DOMAIN),
        ANNOUNCE: _entities(hass, SATELLITE_DOMAIN),
        "same_medium": record is not None and same_medium(hass, record),
    }
    by_action = {
        f"{NOTIFY_PREFIX}{action['service']}": f"{NOTIFY_ACTION} {action['service']}"
        for action in actions
        if not action["broadcast"]
    }
    keys = _Keys(by_action, _entity_keys(found, entities_of), broadcasts)
    found["members"] = members = _members(hass, found, keys)
    found["original"] = _original(record, keys, members) if record else []
    return found


def _entity_keys(found: dict[str, Any], entities_of: dict[str, set[str]]) -> dict[str, str]:
    """The panel's key of each target an entity reaches: a phone's notify entity its Companion app action."""
    keys = {entity: f"{NOTIFY_ACTION} {service}" for service, entities in entities_of.items() for entity in entities}
    keys |= {
        entity["entity_id"]: f"{kind} {entity['entity_id']}"
        for kind in (NOTIFY_ENTITY, SPEAK, ANNOUNCE)
        for entity in found[kind]
    }
    return keys


@dataclass(frozen=True, slots=True)
class _Keys:
    """The panel's key of each target by the channel that reaches it; none for the Companion app's own action, which
    the panel does not show."""

    actions: dict[str, str]
    entities: dict[str, str]
    broadcasts: set[str]
    """The Companion app's own actions."""

    def member(self, hass: HomeAssistant, name: str, entry: dict[str, Any]) -> list[str | None]:
        """The targets a legacy notify group's member is, by the data the group gives it, as the group sends a
        notification again without data of its own: a member send_message the notify entities it names, the Companion
        app's own action the phones it reaches with that data, any other the action."""
        given = entry["data"] if isinstance(entry.get("data"), dict) else {}
        if name == SEND_MESSAGE:
            return [self.entities.get(entity) for entity in notify_entity_targets(hass, given)]
        if name in self.broadcasts:
            return [self.actions.get(phone) for phone in companion_phones(hass, name, given) or []]
        return [self.actions.get(f"{NOTIFY_PREFIX}{name}")]


def _members(hass: HomeAssistant, found: dict[str, Any], keys: _Keys) -> dict[str, list[str]]:
    """Of each group among the targets, the keys of the targets it sends to, groups among them: of a legacy notify
    group its members (`_Keys.member`), of a notify group entity its members. The Companion app's own action has
    none: the panel does not show it."""
    groups: dict[str, list[str | None]] = {}
    for action in found[NOTIFY_ACTION]:
        service = action["service"]
        key = f"{NOTIFY_ACTION} {service}"
        if (entries := legacy_group_entries(hass, service)) is not None:
            groups[key] = [member for name, entry in entries for member in keys.member(hass, name, entry)]
    for entity in found[NOTIFY_ENTITY]:
        channels = entity_group_members(hass, entity["entity_id"]) or []
        groups[keys.entities[entity["entity_id"]]] = [keys.entities.get(channel) for channel in channels]
    return {
        group: listed
        for group, members in groups.items()
        if (listed := [key for key in dict.fromkeys(members) if key and key != group])
    }


def _original(record: NotificationRecord, keys: _Keys, members: dict[str, list[str]]) -> list[str]:
    """The targets the notification went to first, as the panel keys them (a channel that names both an action and
    an entity as both); a group that is still there without the targets it sent to, since sending to both would reach
    them twice. The Companion app's own action counts as the phones it reached, which its calls name."""
    reached = {
        part
        for channel in (*record.devices, *(recipient.id for recipient in record.all_recipients))
        for part in channel.split(CHANNEL_SEPARATOR)
    }
    found = {key for channel in reached for key in (keys.actions.get(channel), keys.entities.get(channel)) if key}
    covered: set[str] = set()
    # In order, so of groups that send to each other only the first counts.
    for key in sorted(found):
        if key not in covered:
            covered |= _leaves(members, key)
    return sorted(found - covered)


def _leaves(members: dict[str, list[str]], group: str) -> set[str]:
    """Every target a group sends to, those of the groups among them too, never the group itself."""
    found: set[str] = set()
    pending = list(members.get(group, ()))
    while pending:
        if (member := pending.pop()) not in found and member != group:
            found.add(member)
            pending.extend(members.get(member, ()))
    return found


def same_medium(hass: HomeAssistant, record: NotificationRecord) -> bool:
    """Whether a notification went through the Companion app, so its actions get image, buttons and tag again."""
    return record.source == NOTIFY_DOMAIN and bool(companion_channels(hass) & record.devices)


def titled(record: NotificationRecord, message: str) -> dict[str, Any]:
    """The message of a notify call, with the notification's title if it has one."""
    return {ATTR_MESSAGE: message, **({ATTR_TITLE: record.title} if record.title else {})}


def calls(hass: HomeAssistant, record: NotificationRecord, chosen: list[dict[str, Any]]) -> list[SendCall]:
    """The calls that send a notification to each chosen target: text only, except a Companion app action for a
    notification that went through the Companion app, which keeps its data (image, buttons, tag; for the app's own
    action, usually notify, also the phones its target names)."""
    companion = companion_channels(hass)
    broadcasts = companion_actions(hass)
    with_data = same_medium(hass, record)
    text = record.spoken_text or record.message
    found = []
    for target in chosen:
        kind = target["kind"]
        if kind == NOTIFY_ENTITY:
            found.append(
                SendCall(NOTIFY_DOMAIN, SEND_MESSAGE, {**titled(record, text), ATTR_ENTITY_ID: target["entity_id"]})
            )
        elif kind == NOTIFY_ACTION:
            service = target["service"]
            if with_data and (f"{NOTIFY_DOMAIN}.{service}" in companion or service in broadcasts):
                data = {**titled(record, record.message), **deepcopy(record.data or {})}
                found.append(SendCall(NOTIFY_DOMAIN, service, data))
            else:
                found.append(SendCall(NOTIFY_DOMAIN, service, titled(record, text)))
        elif kind == SPEAK:
            data = {ATTR_ENTITY_ID: target["engine"], ATTR_MEDIA_PLAYERS: target["entity_id"], ATTR_MESSAGE: text}
            found.append(SendCall(TTS_DOMAIN, "speak", data))
        else:
            data = {ATTR_ENTITY_ID: target["entity_id"], ATTR_MESSAGE: text}
            found.append(SendCall(SATELLITE_DOMAIN, ANNOUNCE, data))
    return found


def _action(
    hass: HomeAssistant, service: str, phones: dict[str, ConfigEntry | None], broadcasts: set[str]
) -> dict[str, Any]:
    """A legacy notify action, a phone's named after it; `broadcast` marks the Companion app's own action, which the
    panel shows by its phones."""
    entry = phones.get(service)
    name = (phone_name(hass, entry) if entry else "") or service
    return {"service": service, "name": name, "companion": service in phones, "broadcast": service in broadcasts}


def _entities(hass: HomeAssistant, domain: str, skip: Collection[str] = ()) -> list[dict[str, str]]:
    """The available entities of a domain by name, without those to skip."""
    states: list[State] = sorted(hass.states.async_all(domain), key=lambda state: state.name.casefold())
    return [
        {"entity_id": state.entity_id, "name": state.name}
        for state in states
        if state.state != "unavailable" and state.entity_id not in skip
    ]
