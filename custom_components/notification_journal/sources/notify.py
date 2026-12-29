"""Record the calls of notify actions."""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, NamedTuple, TypedDict, Unpack

from homeassistant.components.group.notify import add_defaults
from homeassistant.components.notify import ATTR_DATA
from homeassistant.const import (
    CONF_EXCLUDE,
    EVENT_CALL_SERVICE,
)
from homeassistant.core import Event, HomeAssistant, callback

from ..models import (
    ABSENT,
    ATTR_TAG,
    CHANNEL_SEPARATOR,
    SPOKEN_MESSAGE,
    Answer,
    Call,
    NotificationRecord,
    Recipient,
    Status,
    app_data,
    tag_of,
)
from ..origin import replayed_origins, resolve_origin
from ..recipients import (
    NOTIFY_DOMAIN,
    NOTIFY_PREFIX,
    SEND_MESSAGE,
    RecipientResolver,
    companion_actions,
    companion_broadcast,
    companion_channels,
    companion_phones,
    entity_group_leaves,
    entity_group_members,
    entity_present,
    legacy_group_entries,
    legacy_group_members,
    member_defaults,
    notify_entity_targets,
    unique_recipients,
)
from ..runs import context_runs, run_context_id
from ..store import NotificationStore, TagClose
from . import ATTR_MESSAGE, ATTR_TITLE, TARGET_KEYS, Listener, is_resend, new_record

GROUP_CALL_WINDOW = 5.0
"""Seconds after a group's call that its member calls are awaited: a group makes them right away."""
MAX_GROUP_CALLS = 100
"""Group calls whose member calls are awaited at most; beyond them the oldest is given up."""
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
    attached: dict[str, deque[str]]
    """The calls of each member that become calls of the record, as the group that makes each, in the order Home
    Assistant makes them: those on a way through no excluded action or entity, none where the groups were some of
    several targets."""
    context_id: str
    message: str
    started: float
    entity_group: bool
    """A notify group entity calls its members in its own context, a legacy group in a new one."""
    by_run: bool = False
    """Made in the context of an automation's or script's run, whose variables a legacy group's member calls keep."""
    closes: tuple[TagClose, ...] = ()
    """What the call's tags ended, undone on a member's phone its push fails for."""
    command_only: frozenset[str] = frozenset()
    """As in `SentCall`, for what the member calls log."""


class _GroupReach(NamedTuple):
    calls: Counter[str]
    """How often the groups call each channel, once for every way they reach it."""
    recorded: dict[str, deque[str]]
    """For each channel, the ways that pass no excluded action or entity, the groups' own included, and lead on to one
    that is not excluded, as the group at the end of each, level by level as Home Assistant calls them: a group's
    member calls run after the calls already queued."""

    @classmethod
    def empty(cls) -> _GroupReach:
        return cls(Counter(), {})


class _Ends(TypedDict, total=False):
    """What the tags of a tracked call did, as in `SentCall`."""

    closes: tuple[TagClose, ...]
    command_only: frozenset[str]


@dataclass(frozen=True, slots=True)
class SentCall:
    record_id: str | None
    """None for a call that is not recorded but whose tags ended earlier notifications."""
    channel: str
    time: float
    phones: tuple[str, ...] = ()
    """The phones the Companion app's own notify action sends the call to, one after the other."""
    closes: tuple[TagClose, ...] = ()
    """What the call's tags ended, undone on a phone its push fails for."""
    command_only: frozenset[str] = frozenset()
    """For `clear_notification`, the channels that get it only as a command: what fails there is no device of its
    record."""


current_call: ContextVar[SentCall | None] = ContextVar("notification_journal_current_call", default=None)
"""Set while a recorded call, or one whose tags ended notifications, runs: the action runs in the same asyncio context,
so what it logs belongs to the call."""
recent_calls: deque[SentCall] = deque(maxlen=100)
"""The latest such calls, for what an action logs where `current_call` is not set (see `NotifySource`)."""
current_group: ContextVar[_GroupCall | None] = ContextVar("notification_journal_current_group", default=None)
"""Set where a group's call reached the listeners as it was made: a legacy group calls its members in tasks of its own,
which keep it."""


class NotifySource:
    """Record every call of a notify action, legacy actions and notify entities alike.

    A group calls the action of each member itself, right after its own call; those calls are attached to the
    group's record instead of becoming records, matched by member and message. A notify group entity calls its members
    in the context of its call. A legacy notify group calls them each in a context of its own, which no run, user or
    other call has, in tasks that keep the asyncio context of the group's call: they belong to the call `current_group`
    names, else to the call made in the context of the automation's or script's run they are made in, else to the
    latest call made by no run. Member calls are awaited for a few seconds after the group's call.
    Since Home Assistant 2026.7, the call_service event of an action called while another event is being dispatched
    reaches the listeners only afterwards, in the asyncio context of whoever fired the outer event, so `current_group`
    is not set where the group's call was made then; its member calls still run in the run's asyncio context.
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
        # Android sends back what the notification was sent with, as text; iOS neither its tag nor its message.
        tag, message = (
            value if isinstance(value := event.data.get(key), str) and value else None
            for key in (ATTR_TAG, ATTR_MESSAGE)
        )
        if message is not None and tag is None:
            tag = ""  # From Android: the notification had none.
        await self._store.async_add_answer(self.name, answer, tag=tag, message=message)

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
        phone_calls = (
            [
                self._member_call(event, target, channel, channels[0])
                for target, channel in zip(targets, phone_channels, strict=True)
                if channel not in self._excluded and self._excluded.isdisjoint(channels)
            ]
            if targets is not None
            else None
        )
        phones = None if phone_calls is None else [call.channel for call in phone_calls]
        group_calls = None if phones is not None else self._group_calls(service, channels, data)
        one_group = group_calls if service != SEND_MESSAGE or len(channels) == 1 else None
        members = (
            phones
            if phones is not None
            else self._with_phones(list(one_group.calls), service, data)
            if one_group is not None
            else None
        )
        # Several targets with a group among them still reach the phones it reaches.
        members_reached = (
            self._with_phones(list(group_calls.calls), service, data)
            if group_calls is not None and one_group is None
            else members
        )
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
        calls = list(group_calls.calls) if group_calls is not None else []
        all_reached = (*channels, *phone_channels, *calls, *(members_reached or ()))
        excluded = not recipients and not self._excluded.isdisjoint(all_reached)
        command = message in COMMANDS or PREFIXED_COMMAND.fullmatch(message) is not None
        # A tag counts where the call or a group on the way sets one, a command where the Companion app gets it.
        maybe = command or tag_of(data) is not None or (group_calls is not None and service != SEND_MESSAGE)
        companion = companion_channels(self._hass) if maybe else frozenset()
        # A tag acts through a skipped channel, but not on a phone that is skipped itself.
        reached = companion.intersection(members if members is not None else channels) - self._excluded
        tags = {} if command or message == SPOKEN_MESSAGE else self._tags(service, data, reached)
        withdraw = bool(tags) and message == CLEAR_NOTIFICATION
        silent = (withdraw or command) and bool(reached) and companion.issuperset(self._ends(members, channels))
        record = None
        if not excluded and not silent:
            group = channels[0] if members is not None else None
            if withdraw and members is not None:
                recipients = self._text_recipients(members, channels, companion)
            record = self._record(
                event, _with_group_tag(data, tags, reached), channels, recipients, group=group, inner_calls=inner_calls
            )
            self._store.add(record)
            self._fail_absent(record.id, devices)
        closes = self._close_tags(event, tags, withdraw=withdraw, record=record)
        record_id = record.id if record is not None else None
        attached, command_only = self._attached(
            one_group if record is not None else None,
            service,
            channels,
            data,
            companion if withdraw else None,
        )
        _track(record_id, channels, event, phones or (), closes=closes, command_only=command_only)
        if group_calls is not None:
            self._await_members(
                _GroupCall(
                    record_id=record_id,
                    members=group_calls.calls,
                    attached=attached.recorded,
                    context_id=event.context.id,
                    message=message,
                    started=event.time_fired_timestamp,
                    entity_group=service == SEND_MESSAGE,
                    by_run=bool(context_runs(self._hass, event.context.id)),
                    closes=closes,
                    command_only=command_only,
                )
            )

    def _await_members(self, group: _GroupCall) -> None:
        """Await the member calls of a group's call."""
        self._groups.append(group)
        del self._groups[:-MAX_GROUP_CALLS]
        current_group.set(group)

    def _text_recipients(self, members: list[str], channels: list[str], companion: frozenset[str]) -> list[Recipient]:
        """The recipients of `clear_notification` through a group: what is no phone gets it as text, the phones as a
        command."""
        ends = [end for end in self._ends(members, channels) if end not in companion]
        return unique_recipients(r for end in ends for r in self._resolver.for_service(end.removeprefix(NOTIFY_PREFIX)))

    def _attached(
        self,
        reach: _GroupReach | None,
        service: str,
        channels: list[str],
        data: dict[str, Any],
        companion: frozenset[str] | None,
    ) -> tuple[_GroupReach, frozenset[str]]:
        """The member calls of the record (`reach` only for a recorded call with one group), and the channels that get
        it only as a command: for `clear_notification` (`companion` given) the phones and the groups that reach only
        phones."""
        if reach is None:
            return _GroupReach.empty(), frozenset()
        if companion is None:
            return reach, frozenset()
        text = self._group_calls(service, channels, data, skip=companion) or _GroupReach.empty()
        return text, companion | (reach.calls.keys() - text.recorded.keys())

    def _channels(self, service: str, data: dict[str, Any]) -> list[str]:
        """Return the legacy action, or the notify entities a send_message call targets as Home Assistant reads them:
        `entity_id` as a list or a text with commas in any case, `all` as every available notify entity, `none` as
        none, an old-style group as its notify entities, areas and labels resolved, without what `exclude` excludes."""
        if service != SEND_MESSAGE:
            return [f"{NOTIFY_DOMAIN}.{service}"]
        return notify_entity_targets(self._hass, data)

    def _close_tags(
        self,
        event: Event,
        tags: dict[str, frozenset[str]],
        *,
        withdraw: bool,
        record: NotificationRecord | None,
    ) -> tuple[TagClose, ...]:
        """End the earlier notifications with each tag on the phones that got it; return what was ended."""
        if not tags:
            return ()
        by = record.origin if record is not None else resolve_origin(self._hass, event.context, event.time_fired)
        status = Status.WITHDRAWN if withdraw else Status.REPLACED
        closes = tuple(
            TagClose(
                source=self.name,
                tag=tag,
                devices=phones,
                status=status,
                time=event.time_fired,
                by=by,
                record_id=record.id if record is not None else None,
            )
            for tag, phones in tags.items()
        )
        for close in closes:
            self._store.close_tagged(close)
        return closes

    def _tags(self, service: str, data: dict[str, Any], phones: frozenset[str]) -> dict[str, frozenset[str]]:
        """The Companion app's tags the phones a call reaches get, each with its phones: the call's own, or one a group
        on the way adds for a member."""
        own = tag_of(data)
        if own is not None or service == SEND_MESSAGE or legacy_group_members(self._hass, service) is None:
            return {own: phones} if own is not None and phones else {}
        # A group adds its defaults where the call has none, the outer group first, so the outermost tag counts.
        found: dict[str, set[str]] = {}
        for phone in phones:
            defaults = self._member_defaults(service, phone)
            if (tag := next((t for d in defaults if (t := tag_of(d)) is not None), None)) is not None:
                found.setdefault(tag, set()).add(phone)
        return {tag: frozenset(tagged) for tag, tagged in found.items()}

    def _member_defaults(self, service: str, phone: str) -> list[dict[str, Any]]:
        """What the groups on the way add to a call to a phone, also where the Companion app's own action in the group
        reaches it."""
        if found := member_defaults(self._hass, service, phone.removeprefix(NOTIFY_PREFIX)):
            return found
        for action in companion_actions(self._hass):
            if phone in (companion_phones(self._hass, action, {}) or ()) and (
                found := member_defaults(self._hass, service, action)
            ):
                return found
        return []

    def _attach(self, parent: _GroupCall, event: Event, service: str, channels: list[str]) -> None:
        """Attach a group's calls to its members to the group's record."""
        parent.members.subtract(channels)
        attached = [channel for channel in channels if parent.attached.get(channel)]
        if parent.record_id is None or not attached:
            if parent.closes:
                _track(None, channels, event, self._companion_phones(service, event), closes=parent.closes)
            return
        for channel in attached:
            call = self._member_call(event, service, channel, parent.attached[channel].popleft())
            self._store.add_inner_call(parent.record_id, call)
        if service == SEND_MESSAGE:
            self._fail_absent(parent.record_id, attached)
        # The Companion app's own action as a member sends to its phones itself: their calls go under the group too.
        phones = self._companion_phones(service, event)
        for phone in phones:
            self._store.add_inner_call(
                parent.record_id, self._member_call(event, phone.removeprefix(NOTIFY_PREFIX), phone, channels[0])
            )
        _track(parent.record_id, channels, event, phones, closes=parent.closes, command_only=parent.command_only)

    def _companion_phones(self, service: str, event: Event) -> list[str]:
        """The phones a member call of the Companion app's own action sends to, without the skipped ones."""
        sent = dict(event.data.get("service_data") or {})
        found = companion_phones(self._hass, service, sent) if service != SEND_MESSAGE else None
        return [phone for phone in found or () if phone not in self._excluded]

    def _fail_absent(self, record_id: str, devices: list[str]) -> None:
        """Mark the notify entities among the devices that are unavailable or do not exist failed, with Home Assistant's
        warning for them: each at its call of the record, or the record when it has none."""
        for device in devices:
            if not entity_present(self._hass, device):
                error = f"{ABSENT}{device} are missing or not currently available"
                self._store.mark_failed(record_id, device, error)

    def _member_call(self, event: Event, service: str, channel: str, parent: str | None) -> Call:
        """A call to a member of a group, made by the group `parent` or, for the Companion app's own action, in its
        stead."""
        return Call(
            channel=channel,
            recipients=self._recipients(service, [channel]),
            context_id=event.context.id,
            group=self._is_group(service, channel),
            parent=parent,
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
        return (
            legacy_group_members(self._hass, service) is not None
            or companion_phones(self._hass, service, {}) is not None
        )

    def _with_phones(self, channels: list[str], service: str, data: dict[str, Any]) -> list[str]:
        """The channels, the Companion app's own legacy action replaced by the phones it reaches with the call's data
        and what the groups of the call `service` add for it, its `target` included."""
        found: list[str] = []
        for channel in channels:
            action = channel.removeprefix(NOTIFY_PREFIX)
            if service == SEND_MESSAGE or companion_phones(self._hass, action, {}) is None:
                found.append(channel)
                continue
            sent = deepcopy(data)
            for defaults in member_defaults(self._hass, service, action):
                add_defaults(sent, defaults)
            found.extend(companion_phones(self._hass, action, sent) or [])
        return found

    def _ends(self, members: list[str] | None, channels: list[str]) -> list[str]:
        """The channels of a legacy action's call that are no groups: the action, or the members of its group."""
        if members is None:
            return channels
        return [m for m in members if legacy_group_members(self._hass, m.removeprefix(f"{NOTIFY_DOMAIN}.")) is None]

    def _group_calls(
        self, service: str, channels: list[str], data: dict[str, Any], skip: frozenset[str] = frozenset()
    ) -> _GroupReach | None:
        """Return how often the groups among a call's targets call each channel, nested groups included and counted
        once for every way they reach it, or None for no group; `skip` is left out of what is recorded like an excluded
        channel."""
        starts = [f"{NOTIFY_PREFIX}{service}"] if service != SEND_MESSAGE else channels
        known: dict[str, list[str] | None] = {}

        def members_of(channel: str) -> list[str] | None:
            if channel not in known:
                known[channel] = self._group_members(service, channel)
            return known[channel]

        groups = [start for start in starts if members_of(start) is not None]
        if not groups:
            return None
        reach = _GroupReach.empty()
        ways: list[tuple[int, str, str]] = []
        excluded = self._excluded | skip

        def walk(group: str, path: frozenset[str], recorded: bool) -> bool:
            """Count the calls below a channel; whether a recorded way leads from it to a channel that is no group."""
            if (members := members_of(group)) is None:
                # The Companion app's own action sends to its phones without calls of their own to count.
                return recorded and not excluded.issuperset(self._with_phones([group], service, data))
            reaches = False
            for member in members:
                if member not in path:
                    reach.calls[member] += 1
                    if walk(member, path | {member}, recorded and member not in excluded):
                        ways.append((len(path), member, group))
                        reaches = True
            return reaches

        for group in groups:
            walk(group, frozenset({group}), group not in excluded)
        # The walk is depth first; ordered by depth, the ways of one level keep the order Home Assistant calls them in.
        for _, member, group in sorted(ways, key=lambda way: way[0]):
            reach.recorded.setdefault(member, deque()).append(group)
        return reach

    def _group_members(self, service: str, channel: str) -> list[str] | None:
        """The channels a group calls, or None for no group: a legacy group's actions, a member `notify.send_message`
        as the notify entities its data targets, or a notify group entity's members."""
        if service == SEND_MESSAGE:
            return entity_group_members(self._hass, channel)
        if (entries := legacy_group_entries(self._hass, channel.removeprefix(NOTIFY_PREFIX))) is None:
            # A notify group entity a member notify.send_message targets calls its members as well.
            return entity_group_members(self._hass, channel)
        return [
            target
            for name, entry in entries
            for target in (
                notify_entity_targets(self._hass, entry.get("data") or {})
                if name == SEND_MESSAGE
                else [NOTIFY_PREFIX + name]
            )
        ]

    def _parent(self, event: Event, channels: list[str], message: str) -> _GroupCall | None:
        """Return the group call this call is one of the member calls of; a call sending again is none."""
        now = event.time_fired_timestamp
        self._groups = [
            group
            for group in self._groups
            if now - group.started < GROUP_CALL_WINDOW and any(count > 0 for count in group.members.values())
        ]
        if is_resend(event.context.id):
            return None
        candidates = [
            group
            for group in reversed(self._groups)
            if now >= group.started
            and all(group.members[channel] > 0 for channel in channels)
            and message == group.message
        ]
        if not candidates:
            return None
        if group := next((g for g in candidates if g.entity_group and g.context_id == event.context.id), None):
            return group
        if not self._of_legacy_group(event):
            return None
        return _legacy_parent([g for g in candidates if not g.entity_group and g.context_id != event.context.id])

    def _of_legacy_group(self, event: Event) -> bool:
        """Whether a call can be a legacy notify group's call to a member: its context is new, of no run or user."""
        if event.context.user_id is not None:
            return False
        if (replayed := replayed_origins.get()) is not None:
            return event.context.id not in replayed
        return not context_runs(self._hass, event.context.id)


def _legacy_parent(legacy: list[_GroupCall]) -> _GroupCall | None:
    """Of the legacy notify groups' calls a member call can belong to, newest first: the one `current_group` names, else
    the one made in the context of the automation's or script's run the member call is made in, else the latest one
    made by no run, whose member calls keep no run's variables; while the recorder is replayed, which runs nothing,
    the latest."""
    if replayed_origins.get() is not None:
        return next(iter(legacy), None)
    own = run_context_id()
    # A group call a run made names only member calls of that run: the variable outlives the call where it was set.
    if (named := current_group.get()) in legacy and (not named.by_run or named.context_id == own):
        return named
    return next((g for g in legacy if g.context_id == own), None) or next((g for g in legacy if not g.by_run), None)


def _with_group_tag(data: dict[str, Any], tags: dict[str, frozenset[str]], reached: frozenset[str]) -> dict[str, Any]:
    """The call's data, with the tag a group adds for all the phones it reaches as the notification's tag."""
    if tag_of(data) is None and len(tags) == 1 and next(iter(tags.values())) == reached:
        return {**data, ATTR_DATA: {**app_data(data), ATTR_TAG: next(iter(tags))}}
    return data


def _track(
    record_id: str | None,
    channels: list[str],
    event: Event,
    phones: Sequence[str] = (),
    **ends: Unpack[_Ends],
) -> None:
    """Leave a recorded call, or one whose tags ended notifications, for what its action logs; a call of the Companion
    app's own notify action as one call to each phone it reaches, for what is logged where `current_call` is not
    set."""
    if len(channels) != 1 or (record_id is None and not ends.get("closes")):
        return
    sent = event.time_fired_timestamp
    current_call.set(SentCall(record_id, channels[0], sent, tuple(phones), **ends))
    recent_calls.extend(SentCall(record_id, channel, sent, **ends) for channel in phones or channels)


@callback
def _is_notify(event_data: Mapping[str, Any]) -> bool:
    return event_data.get("domain") == NOTIFY_DOMAIN
