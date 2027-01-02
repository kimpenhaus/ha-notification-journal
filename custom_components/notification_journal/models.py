"""The record every source turns a notification into."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from .const import PUSH_TIMEOUT

EVERYONE: str = "*"
"""The user id under which a record counts for every user."""
CHANNEL_SEPARATOR = ", "
"""Between the channels of a record whose call went to several notify entities."""
SPOKEN_MESSAGE = "TTS"
"""The message that makes the Companion app on Android speak `data.tts_text` instead of showing a notification."""
ATTR_TTS_TEXT = "tts_text"
ATTR_TAG = "tag"


def timed_out(error: str | None) -> bool:
    """Whether an error is the Companion app's timeout waiting for its push server, which may have sent the push."""
    return error is not None and error.startswith(PUSH_TIMEOUT)


ABSENT = "Referenced entities "
"""How Home Assistant's warning for an entity it left out, missing or unavailable, begins: the error of such a
device."""


def can_replace(error: str | None, unconfirmed: bool, new_unconfirmed: bool) -> bool:
    """Whether a new error takes the place of an error: where there is none, or a failure where one went unconfirmed."""
    return error is None or (unconfirmed and not new_unconfirmed)


def app_data(data: dict[str, Any] | None) -> dict[str, Any]:
    """Return what a notify call passes on to the app under `data`, such as the Companion app's tag and buttons."""
    inner = data.get("data") if isinstance(data, dict) else None
    return inner if isinstance(inner, dict) else {}


def tag_of(data: dict[str, Any] | None) -> str | None:
    """Return the Companion app's tag (`data.tag`) of a notify call's data."""
    tag = app_data(data).get(ATTR_TAG)
    return tag if isinstance(tag, str) and tag else None


class Status(StrEnum):
    """What is known about the delivery of a notification."""

    SENT = "sent"
    DELIVERED = "delivered"
    """Set by nothing yet: kept for a delivery confirmation from the Companion app."""
    FAILED = "failed"
    MIXED = "mixed"
    """Its devices are in different states: the members of its group were sent, went unconfirmed or failed."""
    UNCONFIRMED = "unconfirmed"
    """The push server did not confirm a push in time, for the notification or a member of its group; none failed."""
    DISMISSED = "dismissed"
    REPLACED = "replaced"
    """Replaced under the bell by one of the same ID, or on each of its phones by one of the same tag."""
    WITHDRAWN = "withdrawn"
    """Removed from each of its phones by `clear_notification` with its tag."""
    ANSWERED = "answered"
    """Shown, never stored: a button of it was tapped, and the device of whoever tapped it, unless it failed there."""


class RecipientKind(StrEnum):
    """What a recipient stands for."""

    PERSON = "person"
    ENTITY = "entity"
    CHANNEL = "channel"
    EVERYONE = "everyone"
    SPEAKER = "speaker"
    CHAT = "chat"


class OriginKind(StrEnum):
    """What sent a notification."""

    AUTOMATION = "automation"
    SCRIPT = "script"
    USER = "user"
    INTEGRATION = "integration"
    SYSTEM = "system"
    UNKNOWN = "unknown"


@dataclass(slots=True)
class Recipient:
    """A person, an entity or a channel a notification went to."""

    kind: RecipientKind
    id: str
    name: str
    picture: str | None = None
    user_id: str | None = None


@dataclass(slots=True)
class Origin:
    """The automation, script, user or integration that sent a notification."""

    kind: OriginKind
    entity_id: str | None = None
    name: str | None = None
    trace_key: str | None = None
    run_id: str | None = None
    user_id: str | None = None
    integration: str | None = None
    imported: bool = False
    """Rebuilt from the recorder for a new journal: no trace, and no integration among the origins."""


@dataclass(slots=True)
class Call:
    """One call of a notify action: one a group made for its members, the call itself, or for a call without a group to
    several notify entities the call to each, which keeps that device's state."""

    channel: str
    recipients: list[Recipient]
    context_id: str
    error: str | None = None
    group: bool = False
    """The member is itself a group, whose members are calls of their own."""
    unconfirmed: bool = False
    """The error is a push the push server did not confirm in time, which may have arrived."""
    ended: Status | None = None
    """Replaced or withdrawn on its device by a newer call with the same tag, when and by whom."""
    ended_time: datetime | None = None
    ended_by: Origin | None = None
    parent: str | None = None
    """The group that made the call: the notification's group or one in it; None when not known, as for a record
    from an earlier version."""

    @property
    def failed(self) -> bool:
        """Whether the call failed for sure: an error that is no unconfirmed push."""
        return bool(self.error) and not self.unconfirmed

    @property
    def state(self) -> Status:
        """How the call ended on its device: failed, else what a tag did there, else unconfirmed or sent."""
        if self.failed:
            return Status.FAILED
        return self.ended or (Status.UNCONFIRMED if self.unconfirmed else Status.SENT)

    def as_dict(self) -> dict[str, Any]:
        """Return the call as plain data."""
        result = asdict(self)
        _iso_ended(self, result)
        return result


def _iso_ended(call: Call, data: dict[str, Any]) -> None:
    """Write the time a tag ended the call into its plain data as text."""
    data["ended_time"] = call.ended_time.isoformat() if call.ended_time else None


DEVICE_RANK = (Status.ANSWERED, Status.SENT, Status.UNCONFIRMED, Status.REPLACED, Status.WITHDRAWN, Status.FAILED)
"""The states of a device, best first: one reached by several calls has the best of theirs."""


def members(calls: list[Call]) -> list[Call]:
    """The calls of a group to its members that are no groups themselves: one for each device it reached."""
    return [call for call in calls if not call.group]


def device_states(calls: list[Call], states: list[Status] | None = None) -> dict[str, Status]:
    """The state of each device a group reached, by channel: the best of its calls' `states`, their own by default."""
    found: dict[str, Status] = {}
    for call, state in zip(calls, states or [call.state for call in calls], strict=True):
        if not call.group:
            found[call.channel] = min(found.get(call.channel, state), state, key=DEVICE_RANK.index)
    return found


def counts_as(status: Status, calls: list[Call]) -> Status | None:
    """What a notification with this status and these calls counts as in the filters and counts: failed when it failed
    or a device of its mixed group did, unconfirmed when it or a device of its mixed group went unconfirmed and none
    failed, else nothing."""
    if status is Status.MIXED:
        states = device_states(calls).values()
        return next((state for state in (Status.FAILED, Status.UNCONFIRMED) if state in states), None)
    return status if status in (Status.FAILED, Status.UNCONFIRMED) else None


@dataclass(slots=True)
class Answer:
    """A button of an actionable notification that someone chose, with the text they typed if it asked for one."""

    action: str
    time: datetime
    user_id: str | None = None
    reply_text: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the answer as plain data."""
        return {**asdict(self), "time": self.time.isoformat()}


@dataclass(slots=True)
class NotificationRecord:
    """A sent notification as the history keeps it."""

    id: str
    time: datetime
    source: str
    channel: str
    title: str | None
    message: str
    data: dict[str, Any] | None
    recipients: list[Recipient]
    origin: Origin
    context_id: str
    status: Status = Status.SENT
    error: str | None = None
    group: str | None = None
    inner_calls: list[Call] = field(default_factory=list)
    source_ref: str | None = None
    status_time: datetime | None = None
    status_by: Origin | None = None
    answers: list[Answer] = field(default_factory=list)
    resent_from: str | None = None
    unconfirmed: bool = False
    """The error is a push the push server did not confirm in time, which may have arrived."""
    replaces: list[str] = field(default_factory=list)
    """The earlier notifications it replaced or withdrew on a phone with its tag."""

    @property
    def counts_as(self) -> Status | None:
        """What it counts as in the filters and counts (`counts_as`)."""
        return counts_as(self.status, self.inner_calls)

    @property
    def failed(self) -> bool:
        """Whether it counts as failed: it failed, or a device of its mixed group did."""
        return self.counts_as is Status.FAILED

    @property
    def device_states(self) -> dict[str, Status]:
        """The state of each device a group reached (`device_states`); one of a user who tapped a button is answered,
        unless its call failed."""
        return device_states(self.inner_calls, self.call_states)

    @property
    def call_states(self) -> list[Status]:
        """How each call under the group ended (`Call.state`), answered for one to whoever tapped a button of the
        notification unless it failed."""
        users = {answer.user_id for answer in self.answers if answer.user_id}
        return [
            Status.ANSWERED
            if not call.group
            and call.state is not Status.FAILED
            and any(recipient.user_id in users for recipient in call.recipients)
            else call.state
            for call in self.inner_calls
        ]

    @property
    def awaits_confirmation(self) -> bool:
        """Whether it, or a device it reached, is unconfirmed and nobody it went to there answered."""
        return Status.UNCONFIRMED in self.device_states.values() or (
            self.status is Status.UNCONFIRMED and not self.answers
        )

    @property
    def shown(self) -> Status:
        """The status the card shows: once a button was tapped answered, or mixed while a device failed or is
        unconfirmed; else the stored one."""
        return self._shown(self.device_states)

    def _shown(self, states: dict[str, Status]) -> Status:
        if not self.answers:
            return self.status
        unsure = {Status.FAILED, Status.UNCONFIRMED} & {*states.values()}
        return Status.MIXED if unsure else Status.ANSWERED

    @property
    def may_link(self) -> bool:
        """Whether it can link to other notifications: it replaced or withdrew some with its tag, or it has a tag, or a
        tag of a group ended it on a device; also once a push that failed afterwards took that mark away."""
        return (
            bool(self.replaces)
            or tag_of(self.data) is not None
            or self.status in (Status.REPLACED, Status.WITHDRAWN)
            or any(call.ended for call in self.inner_calls)
        )

    @property
    def spoken_text(self) -> str | None:
        """What the Companion app spoke for `message: TTS`."""
        text = app_data(self.data).get(ATTR_TTS_TEXT) if self.message == SPOKEN_MESSAGE else None
        return text if isinstance(text, str) and text else None

    @property
    def channels(self) -> list[str]:
        """The channels of the call: one action or group, or the notify entities it went to."""
        return self.channel.split(CHANNEL_SEPARATOR)

    @property
    def devices(self) -> set[str]:
        """The channels the notification reached: those of the call, and those its group called."""
        return {*self.channels, *(call.channel for call in self.inner_calls)}

    @property
    def all_recipients(self) -> list[Recipient]:
        """The recipients, those the calls of a group reached included."""
        return [*self.recipients, *(r for call in self.inner_calls for r in call.recipients)]

    @property
    def user_ids(self) -> set[str]:
        """The users among the recipients, the calls of a group included; EVERYONE for the bell and announcements."""
        recipients = self.all_recipients
        users = {r.user_id for r in recipients if r.user_id}
        if any(r.kind in (RecipientKind.EVERYONE, RecipientKind.SPEAKER) for r in recipients):
            users.add(EVERYONE)
        return users

    def visible_to(self, user_id: str) -> bool:
        """Return whether a user who sees only their own notifications sees this record."""
        users = self.user_ids
        return user_id in users or EVERYONE in users

    def as_dict(self) -> dict[str, Any]:
        """Return the record as plain data."""
        result = asdict(self)
        result["time"] = self.time.isoformat()
        result["status_time"] = self.status_time.isoformat() if self.status_time else None
        result["answers"] = [answer.as_dict() for answer in self.answers]
        call_states = self.call_states
        for call, data, state in zip(self.inner_calls, result["inner_calls"], call_states, strict=True):
            _iso_ended(call, data)
            data["state"] = state
        result["counts_as"] = self.counts_as
        result["device_states"] = states = device_states(self.inner_calls, call_states)
        result["shown"] = self._shown(states)
        return result


def recipient_from_dict(data: dict[str, Any]) -> Recipient:
    """Rebuild a recipient from plain data."""
    return Recipient(**{**data, "kind": RecipientKind(data["kind"])})


def origin_from_dict(data: dict[str, Any]) -> Origin:
    """Rebuild an origin from plain data."""
    return Origin(**{**data, "kind": OriginKind(data["kind"])})


def answer_from_dict(data: dict[str, Any]) -> Answer:
    """Rebuild an answer from plain data."""
    return Answer(**{**data, "time": datetime.fromisoformat(data["time"])})


def call_from_dict(data: dict[str, Any]) -> Call:
    """Rebuild a call from plain data."""
    return Call(
        channel=data["channel"],
        recipients=[recipient_from_dict(r) for r in data["recipients"]],
        context_id=data["context_id"],
        error=data.get("error"),
        group=data.get("group", False),
        unconfirmed=data.get("unconfirmed", False),
        ended=Status(ended) if (ended := data.get("ended")) else None,
        ended_time=datetime.fromisoformat(time) if (time := data.get("ended_time")) else None,
        ended_by=origin_from_dict(by) if (by := data.get("ended_by")) else None,
        parent=data.get("parent"),
    )
