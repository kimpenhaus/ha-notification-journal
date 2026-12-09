"""Record the calls of notify actions."""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, NamedTuple

import voluptuous as vol
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_EXCLUDE,
    ENTITY_MATCH_ALL,
    ENTITY_MATCH_NONE,
    EVENT_CALL_SERVICE,
    STATE_UNAVAILABLE,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import target
from homeassistant.helpers.group import expand_entity_ids

from ..models import (
    ABSENT,
    CHANNEL_SEPARATOR,
    SPOKEN_MESSAGE,
    Answer,
    Call,
    NotificationRecord,
    Recipient,
    Status,
    tag_of,
)
from ..origin import replayed_origins, resolve_origin
from ..recipients import (
    NOTIFY_DOMAIN,
    SEND_MESSAGE,
    RecipientResolver,
    companion_broadcast,
    companion_channels,
    entity_group_leaves,
    entity_group_members,
    legacy_group_members,
    unique_recipients,
)
from ..store import NotificationStore, TagClose
from . import ATTR_MESSAGE, ATTR_TITLE, TARGET_KEYS, Listener, is_resend, new_record

NOTIFY_PREFIX = f"{NOTIFY_DOMAIN}."
GROUP_CALL_WINDOW = 5.0
EVENT_NOTIFICATION_ACTION = "mobile_app_notification_action"
"""Fired by the Companion app when someone taps a button of a notification; its context carries their user."""
ATTR_ACTION = "action"
ATTR_REPLY_TEXT = "reply_text"
CLEAR_NOTIFICATION = "clear_notification"
"""The message that makes the Companion app remove the notification with the same tag."""
COMMANDS = frozenset(
    {
        "clear_badge",
        "delete_alert",
        "remove_channel",
        "request_location_update",
        "update_complications",
        "update_widgets",
    }
)
"""Messages that make the Companion app do something instead of showing a notification."""
PREFIXED_COMMAND = re.compile(r"(command|kiosk)_[a-z_]+")
"""The commands of the Companion app on Android (`command_*`) and in kiosk mode on iOS (`kiosk_*`)."""


def is_command(message: str) -> bool:
    """Whether a message makes the Companion app do something, withdrawing a notification included, instead of showing
    one."""
    return message == CLEAR_NOTIFICATION or message in COMMANDS or PREFIXED_COMMAND.fullmatch(message) is not None


@dataclass(slots=True)
class _GroupCall:
    record_id: str | None
    """None when the call is not recorded, as when the group is excluded: its member calls are dropped too."""
    members: Counter[str]
    """How many calls of each member are still to come, one for every way the groups reach it."""
    attached: Counter[str]
    """How many of them become calls of the record: those on a way through no excluded action or entity, none where
    the groups were some of several targets."""
    context_id: str
    message: str
    started: float
    entity_group: bool
    """A notify group entity calls its members in its own context, a legacy group in a new one."""


class _GroupReach(NamedTuple):
    calls: Counter[str]
    """How often the groups call each channel, once for every way they reach it."""
    recorded: Counter[str]
    """How many of those ways pass no excluded action or entity, the groups' own included, and lead on to one that is
    not excluded."""


@dataclass(frozen=True, slots=True)
class SentCall:
    record_id: str
    channel: str
    time: float
    phones: tuple[str, ...] = ()
    """The phones the Companion app's own notify action sends the call to, one after the other."""


current_call: ContextVar[SentCall | None] = ContextVar("notification_journal_current_call", default=None)
"""Set while a recorded call runs: the action runs in the same asyncio context, so what it logs belongs to the call."""
recent_calls: deque[SentCall] = deque(maxlen=100)
"""The latest recorded calls, for what an action logs where `current_call` is not set (see `NotifySource`)."""


class NotifySource:
    """Record every call of a notify action, legacy actions and notify entities alike.

    A group calls the action of each member itself, right after its own call; those calls are attached to the
    group's record instead of becoming records. They are matched by member, message and time, not by the asyncio
    context: since Home Assistant 2026.7, the call_service event of an action called while another event is being
    dispatched reaches the listeners only afterwards, in the context of whoever fired the outer event, while the group
    calls its members from the context of the call.
    A button someone taps in the Companion app is attached to the record that offered it. A notification
    with a tag replaces the earlier ones with that tag on the Companion app's devices it reaches;
    `clear_notification` with a tag withdraws them there; like the commands to the Companion app, it is no
    record of its own unless it also reaches another service, which gets it as text.
    """

    name = NOTIFY_DOMAIN

    def __init__(
        self,
        hass: HomeAssistant,
        store: NotificationStore,
        *,
        excluded_channels: set[str],
    ) -> None:
        """Bind the source to Home Assistant and the store."""
        self._hass = hass
        self._store = store
        self._excluded = excluded_channels
        self._resolver = RecipientResolver(hass, excluded=excluded_channels)
        self._groups: list[_GroupCall] = []

    def listeners(self) -> list[Listener]:
        """The calls of notify actions and the answers to their buttons."""
        return [(EVENT_CALL_SERVICE, self._handle, _is_notify), (EVENT_NOTIFICATION_ACTION, self._handle_answer, None)]

    async def _handle_answer(self, event: Event) -> None:
        action = event.data.get(ATTR_ACTION)
        if not action or not isinstance(action, str):
            return
        reply = event.data.get(ATTR_REPLY_TEXT)
        answer = Answer(
            action=action,
            time=event.time_fired,
            user_id=event.context.user_id,
            reply_text=str(reply) if reply else None,
        )
        await self._store.async_add_answer(self.name, answer)

    @callback
    def _handle(self, event: Event) -> None:
        current_call.set(None)
        service: str = event.data["service"]
        data: dict[str, Any] = dict(event.data.get("service_data") or {})
        channels = self._channels(service, data)
        if not channels:
            return
        message = str(data.get(ATTR_MESSAGE, ""))

        if (parent := self._parent(event, channels, message)) is not None:
            self._attach(parent, event, service, channels)
            return

        # The Companion app's own action sends to its phones itself, without calls of their own to attach.
        targets = companion_broadcast(self._hass, service, data)
        phone_channels = [f"{NOTIFY_DOMAIN}.{target}" for target in targets or ()]
        phone_calls = None
        if targets is not None:
            phone_calls = [
                self._member_call(event, target, channel)
                for target, channel in zip(targets, phone_channels, strict=True)
                if channel not in self._excluded and self._excluded.isdisjoint(channels)
            ]
        phones = None if phone_calls is None else [call.channel for call in phone_calls]
        group_calls = None if phones is not None else self._group_calls(service, channels)
        one_group = group_calls is not None and (service != SEND_MESSAGE or len(channels) == 1)
        members = phones if phones is not None else list(group_calls.calls) if one_group else None
        devices = (
            entity_group_leaves(self._hass, channels, self._excluded)
            if service == SEND_MESSAGE and members is None
            else []
        )
        if len(devices) > 1:
            # A call without a group to several devices keeps the state of each as a call of its own.
            inner_calls = [
                Call(channel=device, recipients=self._recipients(service, [device]), context_id=event.context.id)
                for device in devices
            ]
            recipients = unique_recipients(r for call in inner_calls for r in call.recipients)
        elif phone_calls is None:
            recipients, inner_calls = self._recipients(service, channels), []
        else:
            recipients = unique_recipients(r for call in phone_calls for r in call.recipients)
            inner_calls = phone_calls
        # An excluded action or entity drops out of the recipients; only a call it leaves none is not recorded.
        all_reached = (*channels, *phone_channels, *(group_calls.calls if group_calls is not None else ()))
        excluded = not recipients and not self._excluded.isdisjoint(all_reached)
        command = message in COMMANDS or PREFIXED_COMMAND.fullmatch(message) is not None
        tag = None if excluded or command or message == SPOKEN_MESSAGE else tag_of(data)
        companion = companion_channels(self._hass) if tag is not None or command else frozenset()
        reached = companion.intersection(members if members is not None else channels)
        withdraw = bool(reached) and message == CLEAR_NOTIFICATION
        silent = (withdraw or command) and bool(reached) and companion.issuperset(self._ends(members, channels))
        record = None
        if not excluded and not silent:
            group = channels[0] if members is not None else None
            record = self._record(event, data, channels, recipients, group=group, inner_calls=inner_calls)
        if tag is not None and reached:
            self._store.close_tagged(
                TagClose(
                    source=self.name,
                    tag=tag,
                    devices=reached,
                    companion=companion,
                    status=Status.WITHDRAWN if withdraw else Status.REPLACED,
                    time=event.time_fired,
                    by=record.origin if record is not None else resolve_origin(self._hass, event.context),
                )
            )
        if record is not None:
            self._store.add(record)
            _track(record.id, channels, event, phones or ())
            self._fail_absent(record.id, devices)
        if group_calls is not None:
            self._groups.append(
                _GroupCall(
                    record_id=record.id if record is not None else None,
                    members=group_calls.calls,
                    attached=group_calls.recorded if one_group else Counter(),
                    context_id=event.context.id,
                    message=message,
                    started=event.time_fired_timestamp,
                    entity_group=service == SEND_MESSAGE,
                )
            )

    def _channels(self, service: str, data: dict[str, Any]) -> list[str]:
        """Return the legacy action, or the notify entities a send_message call targets as Home Assistant reads them:
        `entity_id` as a list or a text with commas in any case, `all` as every available notify entity, `none` as
        none, an old-style group as its notify entities, areas and labels resolved, without what `exclude` excludes."""
        if service != SEND_MESSAGE:
            return [f"{NOTIFY_DOMAIN}.{service}"]
        try:
            named = cv.comp_entity_ids(data[ATTR_ENTITY_ID]) if data.get(ATTR_ENTITY_ID) is not None else []
        except vol.Invalid:  # only in a replayed or hand-made event: a live call fires its event once validated
            named = []
        if named == ENTITY_MATCH_NONE:
            named = []
        exclude = {CONF_EXCLUDE: data[CONF_EXCLUDE]} if CONF_EXCLUDE in data else {}
        if named == ENTITY_MATCH_ALL:
            excluded = target.async_extract_excluded_entity_ids(
                self._hass, target.TargetSelection({ATTR_ENTITY_ID: ENTITY_MATCH_ALL, **exclude}), expand_group=True
            )
            return sorted(
                state.entity_id
                for state in self._hass.states.async_all(NOTIFY_DOMAIN)
                if _present(self._hass, state.entity_id) and state.entity_id not in excluded
            )
        selection = {key: data[key] for key in TARGET_KEYS if key in data and key != ATTR_ENTITY_ID}
        selected = target.async_extract_referenced_entity_ids(
            self._hass, target.TargetSelection({**selection, ATTR_ENTITY_ID: named, **exclude}), expand_group=True
        )
        explicit = [
            entity_id
            for entity_id in expand_entity_ids(self._hass, named)
            if entity_id.startswith(NOTIFY_PREFIX) and entity_id in selected.referenced
        ]
        # What an area, floor, label or device selects reaches only the entities that are available, as in Home
        # Assistant; one the call names counts all the same, as a device that failed (`_fail_absent`).
        indirect = sorted(
            entity_id
            for entity_id in selected.indirectly_referenced - set(explicit)
            if entity_id.startswith(NOTIFY_PREFIX) and _present(self._hass, entity_id)
        )
        return explicit + indirect

    def _attach(self, parent: _GroupCall, event: Event, service: str, channels: list[str]) -> None:
        """Attach a group's calls to its members to the group's record."""
        parent.members.subtract(channels)
        attached = [channel for channel in channels if parent.attached[channel] > 0]
        if parent.record_id is None or not attached:
            return
        parent.attached.subtract(attached)
        for channel in attached:
            self._store.add_inner_call(parent.record_id, self._member_call(event, service, channel))
        if service == SEND_MESSAGE:
            self._fail_absent(parent.record_id, attached)
        _track(parent.record_id, channels, event)

    def _fail_absent(self, record_id: str, devices: list[str]) -> None:
        """Mark the notify entities among the devices that are unavailable or do not exist failed, with Home Assistant's
        warning for them: each at its call of the record, or the record when it has none."""
        for device in devices:
            if not _present(self._hass, device):
                error = f"{ABSENT}{device} are missing or not currently available"
                self._store.mark_failed(record_id, device, error)

    def _member_call(self, event: Event, service: str, channel: str) -> Call:
        """A call to a member of a group, made by the group or, for the Companion app's own action, in its stead."""
        return Call(
            channel=channel,
            recipients=self._recipients(service, [channel]),
            context_id=event.context.id,
            group=self._is_group(service, channel),
        )

    def _record(
        self, event: Event, data: dict[str, Any], channels: list[str], recipients: list[Recipient], **fields: Any
    ) -> NotificationRecord:
        """The record of a call; `fields` are its group and the calls to its members made in its stead."""
        extra = {
            key: value
            for key, value in data.items()
            if key not in (ATTR_MESSAGE, ATTR_TITLE, CONF_EXCLUDE, *TARGET_KEYS)
        }
        return new_record(
            self._hass,
            event,
            source=self.name,
            channel=CHANNEL_SEPARATOR.join(channels),
            title=data.get(ATTR_TITLE),
            message=str(data.get(ATTR_MESSAGE, "")),
            data=extra,
            recipients=recipients,
            **fields,
        )

    def _recipients(self, service: str, channels: list[str]) -> list[Recipient]:
        if service == SEND_MESSAGE:
            return self._resolver.for_entities(channels)
        return self._resolver.for_service(service)

    def _is_group(self, service: str, channel: str) -> bool:
        if service == SEND_MESSAGE:
            return entity_group_members(self._hass, channel) is not None
        return legacy_group_members(self._hass, service) is not None

    def _ends(self, members: list[str] | None, channels: list[str]) -> list[str]:
        """The channels of a legacy action's call that are no groups: the action, or the members of its group."""
        if members is None:
            return channels
        return [m for m in members if legacy_group_members(self._hass, m.removeprefix(f"{NOTIFY_DOMAIN}.")) is None]

    def _group_calls(self, service: str, channels: list[str]) -> _GroupReach | None:
        """Return how often the groups among a call's targets call each channel, nested groups included and counted
        once for every way they reach it, or None for no group."""
        if service != SEND_MESSAGE:
            lookup, starts, prefix = legacy_group_members, [service], f"{NOTIFY_DOMAIN}."
        else:
            lookup, starts, prefix = entity_group_members, channels, ""
        groups = [start for start in starts if lookup(self._hass, start) is not None]
        if not groups:
            return None
        reach = _GroupReach(Counter(), Counter())

        def walk(group: str, path: frozenset[str], recorded: bool) -> bool:
            """Count the calls below a channel; whether a recorded way leads from it to a channel that is no group."""
            if (members := lookup(self._hass, group)) is None:
                return recorded
            reaches = False
            for member in members:
                if member not in path:
                    channel = f"{prefix}{member}"
                    reach.calls[channel] += 1
                    if walk(member, path | {member}, recorded and channel not in self._excluded):
                        reach.recorded[channel] += 1
                        reaches = True
            return reaches

        for group in groups:
            walk(group, frozenset({group}), f"{prefix}{group}" not in self._excluded)
        return reach

    def _parent(self, event: Event, channels: list[str], message: str) -> _GroupCall | None:
        """Return the latest group call this call is one of the member calls of; a call sending again is none."""
        now = event.time_fired_timestamp
        self._groups = [group for group in self._groups if now - group.started < GROUP_CALL_WINDOW]
        if is_resend(event.context.id):
            return None
        return next(
            (
                group
                for group in reversed(self._groups)
                if (event.context.id != group.context_id or group.entity_group)
                and all(group.members[channel] > 0 for channel in channels)
                and message == group.message
                and now >= group.started
            ),
            None,
        )


def _present(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether an entity exists and is available, which Home Assistant needs to send to it; always while the import
    replays past calls, as their entities' state at the time is not known."""
    if replayed_origins.get() is not None:
        return True
    return (state := hass.states.get(entity_id)) is not None and state.state != STATE_UNAVAILABLE


def _track(record_id: str, channels: list[str], event: Event, phones: Sequence[str] = ()) -> None:
    """Leave the call for what its action logs; a call of the Companion app's own notify action as one call to each
    phone it reaches, for what is logged where `current_call` is not set."""
    if len(channels) != 1:
        return
    sent = event.time_fired_timestamp
    current_call.set(SentCall(record_id, channels[0], sent, tuple(phones)))
    recent_calls.extend(SentCall(record_id, channel, sent) for channel in phones or channels)


@callback
def _is_notify(event_data: dict[str, Any]) -> bool:
    return event_data.get("domain") == NOTIFY_DOMAIN
