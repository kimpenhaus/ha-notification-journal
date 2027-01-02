"""Constants of the Notification Journal integration."""

from enum import StrEnum
from typing import Final

DOMAIN: Final = "notification_journal"
TITLE: Final = "Notification Journal"
DATABASE_FILE: Final = "notification_journal.db"
ISSUE_DAMAGED_DATABASE: Final = "damaged_database"
ISSUE_REBUILT_DATABASE: Final = "rebuilt_database"
ISSUE_UNUSABLE_DATABASE: Final = "unusable_database"
ISSUE_NEWER_DATABASE: Final = "newer_database"
ISSUES_URL: Final = "https://github.com/kimpenhaus/ha-notification-journal/issues"
INTERNAL_TRACES: Final = "traces"
INTERNAL_NOTIFY: Final = "notify_services"
INTERNAL_PUSH_ERRORS: Final = "push_errors"
ISSUES_INTERNALS: Final = {
    INTERNAL_TRACES: "missing_traces",
    INTERNAL_NOTIFY: "missing_notify_services",
    INTERNAL_PUSH_ERRORS: "missing_push_errors",
}
"""The repair issue for each of Home Assistant's internals (`internals.py`) an update changed."""
SIGNAL_CHANGED: Final = "notification_journal_changed"
SIGNAL_ARCHIVED: Final = "notification_journal_archived"
"""A user archived notifications or restored them: the user, the IDs, and whether they are archived now."""
EVENT_RECORDED: Final = f"{DOMAIN}_recorded"
"""Fired for every notification recorded live."""
EVENT_FAILED: Final = f"{DOMAIN}_failed"
"""Fired whenever a notification, or a member of its group, is found to have failed."""
EVENT_UNCONFIRMED: Final = f"{DOMAIN}_unconfirmed"
"""Fired whenever the push server did not confirm the push to a device of a notification in time."""
EVENT_ANSWERED: Final = f"{DOMAIN}_answered"
"""Fired for every button of a notification someone taps."""
PUSH_TIMEOUT: Final = "Timeout sending notification to "
"""How the Companion app's error begins when its push server did not answer in time; the push may have gone out."""
GROUP_LOG_WINDOW: Final = 60.0
"""Seconds after a group's call that it may still log a member: it logs once every member call has ended."""
PUSH_WINDOW: Final = 15.0
"""Seconds a push can take before it fails: the Companion app gives up after 10."""
SERVICE_QUERY: Final = "query"
INTEGRATION_KEY_PREFIX: Final = "integration."

PANEL_URL_PATH: Final = "notification-journal"
PANEL_COMPONENT: Final = "notification-journal-panel"
FRONTEND_URL: Final = "/notification_journal"
PANEL_MODULE_URL: Final = f"{FRONTEND_URL}/panel.js"
ICONSET_URL: Final = f"{FRONTEND_URL}/iconset.js"
PANEL_ICON: Final = "notification_journal:bell-stack"

CONF_RETENTION_DAYS: Final = "retention_days"
CONF_MAX_ENTRIES: Final = "max_entries"
CONF_STATISTICS_YEARS: Final = "statistics_years"
CONF_RECORD_NOTIFY: Final = "record_notify"
CONF_EXCLUDED_CHANNELS: Final = "excluded_channels"
CONF_NON_ADMIN_VISIBILITY: Final = "non_admin_visibility"
CONF_HIDE_SECRETS: Final = "hide_secrets"
CONF_HIDDEN_TEXTS: Final = "hidden_texts"
CONF_SHOW_IN_SIDEBAR: Final = "show_in_sidebar"
CONF_PANEL_TITLE: Final = "panel_title"
CONF_PANEL_ICON: Final = "panel_icon"
CONF_RECORD_PERSISTENT: Final = "record_persistent_notifications"
CONF_RECORD_SPEECH: Final = "record_speech"
CONF_RECORD_TELEGRAM: Final = "record_telegram"


class Visibility(StrEnum):
    """What a user without administrator rights sees in the panel."""

    OWN = "own"
    NONE = "none"


MIN_RETENTION_DAYS: Final = 1
MAX_RETENTION_DAYS: Final = 3650
MIN_MAX_ENTRIES: Final = 100
MAX_MAX_ENTRIES: Final = 1_000_000
MIN_STATISTICS_YEARS: Final = 2
MAX_STATISTICS_YEARS: Final = 10

DEFAULT_OPTIONS: Final = {
    CONF_RETENTION_DAYS: 90,
    CONF_MAX_ENTRIES: 100_000,
    CONF_STATISTICS_YEARS: MIN_STATISTICS_YEARS,
    CONF_RECORD_NOTIFY: True,
    CONF_RECORD_PERSISTENT: True,
    CONF_RECORD_SPEECH: True,
    CONF_RECORD_TELEGRAM: True,
    CONF_EXCLUDED_CHANNELS: [],
    CONF_NON_ADMIN_VISIBILITY: Visibility.OWN.value,
    CONF_HIDE_SECRETS: True,
    CONF_HIDDEN_TEXTS: [],
    CONF_SHOW_IN_SIDEBAR: True,
}
