"""Record the notifications Home Assistant sends and show them in a panel."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import SECRET_YAML

from .automations import async_register_services, event_data
from .const import (
    CONF_EXCLUDED_CHANNELS,
    CONF_HIDDEN_TEXTS,
    CONF_HIDE_SECRETS,
    CONF_MAX_ENTRIES,
    CONF_NON_ADMIN_VISIBILITY,
    CONF_PANEL_ICON,
    CONF_PANEL_TITLE,
    CONF_RECORD_NOTIFY,
    CONF_RECORD_PERSISTENT,
    CONF_RECORD_SPEECH,
    CONF_RECORD_TELEGRAM,
    CONF_RETENTION_DAYS,
    CONF_SHOW_IN_SIDEBAR,
    CONF_STATISTICS_YEARS,
    DATABASE_FILE,
    DEFAULT_OPTIONS,
    DOMAIN,
    EVENT_ANSWERED,
    EVENT_FAILED,
    EVENT_RECORDED,
    EVENT_UNCONFIRMED,
    ISSUE_DAMAGED_DATABASE,
    ISSUE_NEWER_DATABASE,
    ISSUE_REBUILT_DATABASE,
    ISSUE_UNUSABLE_DATABASE,
    ISSUES_INTERNALS,
    ISSUES_URL,
    SIGNAL_CHANGED,
    Visibility,
)
from .failures import watch_failures
from .hidden import HIDDEN_TEXTS, HiddenTexts, load_hidden_texts
from .importer import async_import
from .internals import check_internals
from .models import Answer
from .panel import async_panel_title, async_register_frontend, async_register_panel, async_remove_panel
from .recipients import qualify_channel
from .runs import Runs
from .sources import EventSource
from .sources.notify import NotifySource
from .sources.persistent import PersistentNotificationSource
from .sources.speech import SpeechSource
from .sources.telegram import TelegramSource
from .store import NewerSchemaError, NotificationStore, SetAside, UnavailableError, remove_database, set_aside_damaged
from .today import TodayCounts
from .traces import RunWatcher
from .websocket_api import async_register

PLATFORMS = [Platform.SENSOR]
EVENTS = {
    "added": EVENT_RECORDED,
    "failed": EVENT_FAILED,
    "unconfirmed": EVENT_UNCONFIRMED,
    "answered": EVENT_ANSWERED,
}
"""The event fired for each change of the store that automations hear of; all but the first reach the panel as an
update."""
PURGE_INTERVAL = timedelta(days=1)
IMPORT_BEFORE = "import_before"
"""Kept in the entry's data from when the database is created until the import from the recorder is done: up to when it
reads."""
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class RuntimeData:
    """What the integration holds while it is loaded."""

    store: NotificationStore
    counts: TodayCounts
    """Today's counts for the sensors."""
    stop: list[CALLBACK_TYPE] = field(default_factory=list)
    """What feeds the store: the sources, the import, the purge timer and the change forwarding, stopped before it
    closes."""


type NotificationJournalConfigEntry = ConfigEntry[RuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the WebSocket commands, the actions and the panel's scripts."""
    async_register(hass)
    async_register_services(hass)
    async_register_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NotificationJournalConfigEntry) -> bool:
    """Set up the integration from its config entry."""
    options = {**DEFAULT_OPTIONS, **entry.options}
    title = options.get(CONF_PANEL_TITLE) or await async_panel_title(hass)
    again = HIDDEN_TEXTS in hass.data
    hass.data[HIDDEN_TEXTS] = await hass.async_add_executor_job(_load_hidden_texts, hass, options)
    database = hass.config.path(DATABASE_FILE)
    store = NotificationStore(database)
    try:
        await hass.async_add_executor_job(_set_aside_damaged, hass, database)
        created = await store.async_open()
    except Exception as err:
        await store.async_close()
        _report_unusable(hass, entry, err)
        if isinstance(err, NewerSchemaError):
            raise ConfigEntryError(str(err)) from err
        if isinstance(err, UnavailableError):
            raise ConfigEntryNotReady(str(err)) from err
        raise
    if created:
        hass.config_entries.async_update_entry(entry, data={**entry.data, IMPORT_BEFORE: dt_util.utcnow().timestamp()})
    runtime = RuntimeData(store=store, counts=TodayCounts(hass, entry, store))
    try:
        sources = _start(hass, entry, store, runtime.stop, options)
        if options[CONF_RECORD_PERSISTENT]:
            runtime.stop.append(await PersistentNotificationSource(hass, store).async_start())
        await runtime.counts.async_config_entry_first_refresh()
        runtime.stop.extend(runtime.counts.follow())
    except Exception as err:
        _stop(runtime)
        await store.async_close()
        # The first refresh raises its own error from that of the database.
        if isinstance(error := err.__cause__ or err, sqlite3.Error):
            _report_unusable(hass, entry, error)
        raise
    for issue in (ISSUE_NEWER_DATABASE, ISSUE_UNUSABLE_DATABASE):
        ir.async_delete_issue(hass, DOMAIN, issue)
    entry.runtime_data = runtime
    if (before := entry.data.get(IMPORT_BEFORE)) is not None:

        @callback
        def start_import(_: HomeAssistant) -> None:
            # Once Home Assistant has started, so the notify entities and groups an old call named are there.
            importing = entry.async_create_background_task(
                hass,
                _import(hass, entry, sources, dt_util.utc_from_timestamp(before), options),
                "notification_journal import",
            )

            def cancel_import() -> None:
                importing.cancel()

            runtime.stop.append(cancel_import)

        runtime.stop.append(async_at_started(hass, start_import))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async_register_panel(
        hass,
        require_admin=options[CONF_NON_ADMIN_VISIBILITY] == Visibility.NONE,
        show_in_sidebar=bool(options[CONF_SHOW_IN_SIDEBAR]),
        title=title,
        icon=options.get(CONF_PANEL_ICON),
    )
    entry.async_on_unload(lambda: async_remove_panel(hass))
    if again:
        # Panels stay open across a reload and may still show what is hidden now.
        async_dispatcher_send(hass, SIGNAL_CHANGED, "reload", "", None)
    return True


def _set_aside_damaged(hass: HomeAssistant, database: str) -> None:
    """Set a damaged database aside and report it from here: a setup cancelled meanwhile would not, and the next one
    finds no damage."""
    if (damaged := set_aside_damaged(database)) is not None:
        hass.loop.call_soon_threadsafe(_report_damage, hass, damaged)


@callback
def _report_damage(hass: HomeAssistant, damaged: SetAside) -> None:
    """Tell in the repairs that a rebuilt or a new journal replaced a damaged one, until someone confirms it."""
    issue = ISSUE_REBUILT_DATABASE if damaged.rebuilt else ISSUE_DAMAGED_DATABASE
    # An ignored issue would stay ignored when the next damage reports it again.
    ir.async_delete_issue(hass, DOMAIN, issue)
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue,
        is_fixable=True,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key=issue,
        translation_placeholders={"file": damaged.file.name},
    )


@callback
def _report_unusable(hass: HomeAssistant, entry: NotificationJournalConfigEntry, error: BaseException) -> None:
    """Tell in the repairs why the journal does not start, until it does."""
    issue, other = ISSUE_UNUSABLE_DATABASE, ISSUE_NEWER_DATABASE
    if isinstance(error, NewerSchemaError):
        issue, other = other, issue
    ir.async_delete_issue(hass, DOMAIN, other)
    # Every user can read it: no text of another error, which may quote a notification, and no folder.
    ours = isinstance(error, (NewerSchemaError, UnavailableError, sqlite3.Error))
    text = str(error).replace(hass.config.path(""), "") if ours else type(error).__name__
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue,
        config_entry_id=entry.entry_id,
        is_fixable=False,
        severity=ir.IssueSeverity.ERROR,
        translation_key=issue,
        translation_placeholders={"error": text},
    )


@callback
def _report_internals(entry: NotificationJournalConfigEntry, hass: HomeAssistant, _now: datetime | None = None) -> None:
    """Tell in the repairs what the journal no longer finds in Home Assistant, until it does."""
    for name, found in check_internals(hass).items():
        issue = ISSUES_INTERNALS[name]
        if found:
            ir.async_delete_issue(hass, DOMAIN, issue)
        if found is not False:
            continue
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue,
            # Home Assistant hides the issue while the entry is disabled, and removes it with the entry.
            config_entry_id=entry.entry_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            learn_more_url=ISSUES_URL,
            translation_key=issue,
            translation_placeholders={"version": HA_VERSION},
        )


def _load_hidden_texts(hass: HomeAssistant, options: dict[str, Any]) -> HiddenTexts:
    """Read the texts the panel hides, from the options and `secrets.yaml`."""
    own = [url for url in (hass.config.internal_url, hass.config.external_url) if url]
    if hass.config.api is not None:
        own.append(f"http://homeassistant.local:{hass.config.api.port}")
    secrets_file = hass.config.path(SECRET_YAML) if options[CONF_HIDE_SECRETS] else None
    return load_hidden_texts(options[CONF_HIDDEN_TEXTS], secrets_file, own)


async def async_unload_entry(hass: HomeAssistant, entry: NotificationJournalConfigEntry) -> bool:
    """Unload the config entry: its sensors, everything that writes to the store, then the store."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    _stop(entry.runtime_data)
    await entry.runtime_data.counts.async_shutdown()
    await entry.runtime_data.store.async_close()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: NotificationJournalConfigEntry) -> None:
    """Remove the journal with the integration, so a new setup starts empty and imports from the recorder again."""
    try:
        await hass.async_add_executor_job(remove_database, hass.config.path(DATABASE_FILE))
    finally:
        # Only now: it waits for a cancelled setup, which may still report damage.
        for issue in (ISSUE_DAMAGED_DATABASE, ISSUE_REBUILT_DATABASE):
            ir.async_delete_issue(hass, DOMAIN, issue)


async def _import(
    hass: HomeAssistant,
    entry: NotificationJournalConfigEntry,
    sources: list[EventSource],
    before: datetime,
    options: dict[str, Any],
) -> None:
    """Import from the recorder once and purge; an import cut short starts over. Open panels reload once at the end."""
    store = entry.runtime_data.store
    async with store.async_batch():
        await store.async_forget_imported()
        await async_import(hass, sources, before)
        await store.async_purge(*_purge_limits(options))
    hass.config_entries.async_update_entry(
        entry, data={key: value for key, value in entry.data.items() if key != IMPORT_BEFORE}
    )


def _purge_limits(options: dict[str, Any]) -> tuple[int, int, int]:
    """Return how long and how many notifications are kept, and for how many years the counts."""
    return int(options[CONF_RETENTION_DAYS]), int(options[CONF_MAX_ENTRIES]), int(options[CONF_STATISTICS_YEARS])


def _start(
    hass: HomeAssistant,
    entry: NotificationJournalConfigEntry,
    store: NotificationStore,
    stop: list[CALLBACK_TYPE],
    options: dict[str, Any],
) -> list[EventSource]:
    """Start the purge, the forwarding of changes to subscribers and the event sources; return the sources."""
    limits = _purge_limits(options)

    @callback
    def _purge(_now: datetime | None = None) -> None:
        entry.async_create_background_task(hass, store.async_purge(*limits), "notification_journal purge")

    async def _publish(change: str, record_id: str, answer: Answer | None) -> None:
        record = None
        if change == "updated" or change in EVENTS:
            try:
                record = await store.async_get(record_id)
            except RuntimeError:
                return
            if record is None:
                return
            # An answer or a newer notification with its tag may have come before this read, as after a backup.
            settled = change == "unconfirmed" and not record.awaits_confirmation
            if (event := EVENTS.get(change)) is not None and not settled:
                hass.bus.async_fire(event, event_data(hass, record, answer))
        seen = "updated" if change in EVENTS and change != "added" else change
        async_dispatcher_send(hass, SIGNAL_CHANGED, seen, record_id, record)

    @callback
    def _changed(change: str, record_id: str, answer: Answer | None) -> None:
        entry.async_create_background_task(hass, _publish(change, record_id, answer), "notification_journal change")

    stop.append(store.async_add_listener(_changed))
    _purge()
    stop.append(async_track_time_interval(hass, _purge, PURGE_INTERVAL))
    # Once everything is set up, and again for the phones, groups and runs that come later.
    stop.append(async_at_started(hass, partial(_report_internals, entry)))
    stop.append(async_track_time_interval(hass, partial(_report_internals, entry, hass), PURGE_INTERVAL))
    excluded = {qualify_channel(channel) for channel in options[CONF_EXCLUDED_CHANNELS]}
    if options[CONF_RECORD_NOTIFY]:
        stop.append(watch_failures(hass, store, excluded))
    stop.append(Runs(hass).start())
    stop.append(RunWatcher(hass, store).start())
    sources: list[EventSource] = []
    for option, source in (
        (CONF_RECORD_NOTIFY, NotifySource),
        (CONF_RECORD_SPEECH, SpeechSource),
        (CONF_RECORD_TELEGRAM, TelegramSource),
    ):
        if options[option]:
            sources.append(started := source(hass, store, excluded_channels=excluded))
            stop.extend(
                hass.bus.async_listen(kind, handler, event_filter=check) for kind, handler, check in started.listeners()
            )
    return sources


def _stop(runtime: RuntimeData) -> None:
    while runtime.stop:
        runtime.stop.pop()()
