"""The diagnostics a user downloads for a bug report: counts and states, no texts, names or entity IDs.

Home Assistant adds the versions, the setup times and the repair issues.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from . import IMPORT_BEFORE, NotificationJournalConfigEntry
from .const import (
    CONF_EXCLUDED_CHANNELS,
    CONF_HIDDEN_TEXTS,
    CONF_PANEL_ICON,
    CONF_PANEL_TITLE,
    DATABASE_FILE,
    DEFAULT_OPTIONS,
)
from .internals import check_internals
from .models import Status
from .recipients import NOTIFY_DOMAIN, legacy_services
from .sources.notify import NotifySource
from .sources.persistent import PersistentNotificationSource
from .sources.speech import SpeechSource
from .sources.telegram import TelegramSource
from .store import database_files

SOURCES = {source.name for source in (NotifySource, PersistentNotificationSource, SpeechSource, TelegramSource)}
OTHER = "other"
"""Stands for a source or status the journal does not know, as from a damaged database: it may be any text."""

COUNTED_OPTIONS = (CONF_EXCLUDED_CHANNELS, CONF_HIDDEN_TEXTS)
"""Lists that hold entity IDs or texts: only how many."""
CHOSEN_OPTIONS = (CONF_PANEL_TITLE, CONF_PANEL_ICON)
"""Texts of the user's own: only whether there is one."""


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: NotificationJournalConfigEntry
) -> dict[str, Any]:
    """Return the diagnostics, without the journal's content where it is not loaded."""
    return {
        "state": entry.state.value,
        "options": _options({**DEFAULT_OPTIONS, **entry.options}),
        "database": {
            "sqlite": sqlite3.sqlite_version,
            "files": await hass.async_add_executor_job(database_files, hass.config.path(DATABASE_FILE)),
            "import_pending": IMPORT_BEFORE in entry.data,
            "content": await _content(entry),
        },
        "internals": check_internals(hass),
        "notify": {
            "entities": len(hass.states.async_entity_ids(NOTIFY_DOMAIN)),
            # Only what Home Assistant knows as an integration: after a change the keys could be names.
            "services": {
                platform: len(services)
                for platform, services in legacy_services(hass).items()
                if f"{platform}.{NOTIFY_DOMAIN}" in hass.config.components
            },
        },
    }


async def _content(entry: NotificationJournalConfigEntry) -> dict[str, Any] | None:
    """Return what the journal holds in numbers, or the kind of error where its database broke since the start."""
    if entry.state is not ConfigEntryState.LOADED:
        return None
    try:
        content = await entry.runtime_data.store.async_summary()
    except Exception as error:
        # Not its text, which may quote a notification.
        return {"error": getattr(error, "sqlite_errorname", type(error).__name__)}
    content["notifications"] = _known(content["notifications"])
    return content


def _known(counts: dict[tuple[str, str], int]) -> dict[str, dict[str, int]]:
    """Return the counts by source and status."""
    known: dict[str, dict[str, int]] = {}
    for (source, status), count in counts.items():
        by_status = known.setdefault(source if source in SOURCES else OTHER, {})
        shown = status if status in Status else OTHER
        by_status[shown] = by_status.get(shown, 0) + count
    return known


def _options(options: dict[str, Any]) -> dict[str, Any]:
    """Return the options that are known, those that may name something of the user's only counted."""
    shown = {key: options[key] for key in DEFAULT_OPTIONS}
    shown.update({key: len(options[key]) for key in COUNTED_OPTIONS})
    shown.update({key: bool(options.get(key)) for key in CHOSEN_OPTIONS})
    return shown
