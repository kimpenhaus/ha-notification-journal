"""Mark a notification failed when the action that sent it reports an error it does not raise.

The Companion app's notify actions catch a push that fails (push server unreachable, timeout, rate limit) and only
log it; the action itself succeeds. A timeout makes it unconfirmed instead: the push server may have sent the push
and only answered too late. The log line is written while the action runs, in the asyncio context of the
call, where the notify source has left which record and channel the call belongs to. A call whose event reached the
notify source late (see `NotifySource`) left nothing there; its log line goes to the latest call to the device it
names, if that call was made while the push could still be running. The Companion app's own notify action, usually
notify.notify, sends to its phones one after the other; its log line goes to the phone it names.
"""

from __future__ import annotations

import logging

from homeassistant.core import CALLBACK_TYPE, HomeAssistant

from .models import timed_out
from .recipients import MOBILE_APP_DOMAIN, NOTIFY_DOMAIN, mobile_app_entry
from .sources.notify import SentCall, current_call, recent_calls
from .store import NotificationStore

MOBILE_APP_LOGGER = "homeassistant.components.mobile_app.notify"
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
                self._store.mark_failed(call.record_id, named[0], message, unconfirmed=timed_out(message))
            if named:
                return  # Several phones of the same name: which one failed is unknown.
            call = None
        if call is None or not _names_target(self._hass, call.channel, message):
            call = _latest_call_to(self._hass, message, record.created)
        if call is not None:
            self._store.mark_failed(call.record_id, call.channel, message, unconfirmed=timed_out(message))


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


def watch_failures(hass: HomeAssistant, store: NotificationStore) -> CALLBACK_TYPE:
    """Start watching the Companion app's log for failed pushes; return how to stop."""
    handler = _FailureLog(hass, store)
    logger = logging.getLogger(MOBILE_APP_LOGGER)
    logger.addHandler(handler)
    return lambda: logger.removeHandler(handler)
