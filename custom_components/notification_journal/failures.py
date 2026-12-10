"""Mark a notification failed when the action that sent it reports an error it does not raise.

The Companion app's notify actions catch a push that fails (push server unreachable, timeout, rate limit) and only
log it; the action itself succeeds. A timeout makes it unconfirmed instead: the push server may have sent the push
and only answered too late. The log line is written while the action runs, in the asyncio context of the
call, where the notify source has left which record and channel the call belongs to. A call whose event reached the
notify source late (see `NotifySource`) left nothing there; its log line goes to the latest call to the device it
names, if that call was made while the push could still be running. The Companion app's own notify action, usually
notify.notify, sends to its phones one after the other; its log line goes to the phone it names. A legacy notify group
logs each member it could not reach; that member fails at the group's record.
"""

from __future__ import annotations

import logging
import re

from homeassistant.core import CALLBACK_TYPE, HomeAssistant

from .models import Call, Status, timed_out
from .recipients import (
    MOBILE_APP_DOMAIN,
    NOTIFY_DOMAIN,
    NOTIFY_PREFIX,
    SEND_MESSAGE,
    RecipientResolver,
    companion_channels,
    companion_phones,
    legacy_group_entries,
    mobile_app_entry,
    notify_entity_targets,
)
from .sources.notify import SentCall, current_call, recent_calls
from .store import NotificationStore

MOBILE_APP_LOGGER = "homeassistant.components.mobile_app.notify"
GROUP_LOGGER = "homeassistant.components.group.notify"
GROUP_LOG_WINDOW = 60.0
"""Seconds after a group's call that it may still log a member: it logs once every member call has ended."""
GROUP_FAILURE = re.compile(r"Failed to send notification to (notify\.\S+) from notify group (notify\.\S+): (.*)", re.S)
"""How a notify group logs a member it could not reach: the member, the group, and the member's error."""
PUSH_WINDOW = 15.0
"""Seconds a push can take before it fails: the Companion app gives up after 10."""


class _FailureLog(logging.Handler):
    def __init__(self, hass: HomeAssistant, store: NotificationStore) -> None:
        super().__init__(logging.WARNING)
        self._hass = hass
        self._store = store

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        call = current_call.get()
        if call is not None and call.phones:
            named = _named_phones(self._hass, call.phones, message)
            if len(named) == 1:
                _fail(self._store, call, named[0], message)
            if named:
                return  # Several phones of the same name: which one failed is unknown.
            call = None
        if call is None or not _names_target(self._hass, call.channel, message):
            call = _latest_call_to(self._hass, message, record.created)
        if call is not None:
            _fail(self._store, call, call.channel, message)


def _fail(store: NotificationStore, call: SentCall, channel: str, error: str) -> None:
    """Mark a call's push to a phone failed."""
    if call.record_id is not None:
        store.mark_failed(call.record_id, channel, error, unconfirmed=timed_out(error))
    _reopen(store, call, channel, error)


def _reopen(store: NotificationStore, call: SentCall, channel: str, error: str) -> None:
    """Undo what the call's tags ended on a device it failed for, as the device still shows it; a timeout counts as
    arrived."""
    if not timed_out(error):
        for close in call.closes:
            if channel in close.devices:
                store.reopen_tagged(close, channel)


class _GroupFailureLog(logging.Handler):
    """Fails the member a notify group logs it could not reach, at the group's call it runs in; a member Home Assistant
    rejected or does not know made no call to record, so it gets one."""

    def __init__(self, hass: HomeAssistant, store: NotificationStore, excluded: set[str]) -> None:
        super().__init__(logging.WARNING)
        self._hass = hass
        self._store = store
        self._excluded = excluded
        self._resolver = RecipientResolver(hass, excluded=excluded)

    def emit(self, record: logging.LogRecord) -> None:
        if (found := GROUP_FAILURE.fullmatch(record.getMessage())) is None:
            return
        member, group, error = found.groups()
        # The group's own call, as the notify source left it where the group runs; else its latest recorded call.
        if (call := current_call.get()) is None or call.channel != group:
            call = next(
                (
                    c
                    for c in reversed(recent_calls)
                    if c.channel == group and 0 <= record.created - c.time < GROUP_LOG_WINDOW
                ),
                None,
            )
        if call is None:
            return
        resolver = self._resolver
        if member == f"{NOTIFY_PREFIX}{SEND_MESSAGE}":
            # A member notify.send_message failed for each notify entity its data targets; the log does not say which
            # of several such members it was.
            entries = legacy_group_entries(self._hass, group.removeprefix(NOTIFY_PREFIX)) or []
            devices = [
                device
                for name, entry in entries
                if name == SEND_MESSAGE
                for device in notify_entity_targets(self._hass, entry.get("data") or {})
            ]
            found = [(device, resolver.for_entities([device])) for device in devices]
        elif (phones := companion_phones(self._hass, member.removeprefix(NOTIFY_PREFIX), {})) is not None:
            # The Companion app's own action as a member failed for each of its phones.
            found = [(phone, resolver.for_service(phone.removeprefix(NOTIFY_PREFIX))) for phone in phones]
        else:
            found = [(member, resolver.for_service(member.removeprefix(NOTIFY_PREFIX)))]
        # clear_notification reaches the phones as a command: its record holds only what gets it as text.
        withdrew = any(close.status is Status.WITHDRAWN for close in call.closes)
        phones = companion_channels(self._hass) if withdrew else frozenset()
        for channel, recipients in found:
            if channel not in self._excluded:
                if call.record_id is not None and channel not in phones:
                    # A member that made no call has no context of its own.
                    failed = Call(channel, recipients, context_id="", error=error, unconfirmed=timed_out(error))
                    self._store.fail_member(call.record_id, failed)
                _reopen(self._store, call, channel, error)


def _title(hass: HomeAssistant, channel: str) -> str | None:
    """The name of the Companion app's device a legacy notify action sends to, as its errors name it."""
    entry = mobile_app_entry(hass, channel.removeprefix(f"{NOTIFY_DOMAIN}."))
    return entry.title if entry is not None else None


def _latest_call_to(hass: HomeAssistant, message: str, logged: float) -> SentCall | None:
    """Return the latest call to the Companion app's device a message names, made at most a push's time before."""
    for call in reversed(recent_calls):
        if 0 <= logged - call.time < PUSH_WINDOW and _names(message, _title(hass, call.channel)):
            return call
    return None


def _names(message: str, title: str | None) -> bool:
    """Whether a message names the device with this name: the Companion app's errors end with "to" and its name, so a
    device whose name is only the end of another's, such as "Phone" of "My Phone", is not named."""
    return bool(title) and message.rstrip().endswith(f" to {title}")


def _named_phones(hass: HomeAssistant, phones: tuple[str, ...], message: str) -> list[str]:
    """Return the phones whose device a message names by the longest name that fits; several when they share it."""
    titles = {phone: title for phone in phones if _names(message, title := _title(hass, phone))}
    longest = max(map(len, titles.values()), default=0)
    return [phone for phone, title in titles.items() if len(title) == longest]


def _names_target(hass: HomeAssistant, channel: str, message: str) -> bool:
    """Whether a message names no device, or the device the channel sends to.

    The Companion app names the device in its error; a push it falls back to later, outside of its own call, could
    otherwise be attributed to the call whose context it runs in.
    """
    title = _title(hass, channel)
    return (
        title is None
        or _names(message, title)
        or not any(_names(message, other.title) for other in hass.config_entries.async_entries(MOBILE_APP_DOMAIN))
    )


def watch_failures(hass: HomeAssistant, store: NotificationStore, excluded: set[str]) -> CALLBACK_TYPE:
    """Start watching the Companion app's log for failed pushes, and the notify groups' for members they could not
    reach, those of `excluded` left out; return how to stop."""
    handlers = {MOBILE_APP_LOGGER: _FailureLog(hass, store), GROUP_LOGGER: _GroupFailureLog(hass, store, excluded)}
    for name, handler in handlers.items():
        logging.getLogger(name).addHandler(handler)

    def stop() -> None:
        for name, handler in handlers.items():
            logging.getLogger(name).removeHandler(handler)

    return stop
