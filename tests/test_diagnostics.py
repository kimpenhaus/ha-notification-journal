"""Tests of the diagnostics, and of the repair issues that tell what the journal cannot use."""

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.components.trace.models import ActionTrace, RestoredTrace
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import translation
from homeassistant.helpers.json import ExtendedJSONEncoder
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.notification_journal import PURGE_INTERVAL
from custom_components.notification_journal import store as store_module
from custom_components.notification_journal.const import (
    CONF_EXCLUDED_CHANNELS,
    CONF_HIDDEN_TEXTS,
    CONF_PANEL_TITLE,
    DATABASE_FILE,
    DEFAULT_OPTIONS,
    DOMAIN,
    INTERNAL_NOTIFY,
    INTERNAL_PUSH_ERRORS,
    INTERNAL_TRACES,
    ISSUE_NEWER_DATABASE,
    ISSUE_UNUSABLE_DATABASE,
    ISSUES_INTERNALS,
)
from custom_components.notification_journal.diagnostics import async_get_config_entry_diagnostics
from custom_components.notification_journal.internals import check_internals
from custom_components.notification_journal.store import SCHEMA_VERSION, Query

PRIVATE = ("anna", "Anna", "Garage", "Door", "hunter2", "webhook", "Our messages")
"""What the made-up home holds that a bug report must not."""


def _entry(hass: HomeAssistant, **options: object) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, options={**DEFAULT_OPTIONS, **options})
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def home(hass: HomeAssistant) -> None:
    """A home with an automation, a notify group and a phone with the Companion app."""
    hass.services.async_register("notify", "phone_anna", lambda _: None)
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "id": "anna_door",
                "triggers": {"trigger": "event", "event_type": "ping"},
                "actions": {"action": "notify.family", "data": {"title": "Garage", "message": "Door open"}},
            }
        },
    )
    group = {"platform": "group", "name": "family", "services": [{"action": "phone_anna"}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    hass.data["notify_services"]["mobile_app"] = [
        SimpleNamespace(_service_name="notify", registered_targets={"mobile_app_anna": "webhook-anna"})
    ]
    hass.config.components.update({"mobile_app", "mobile_app.notify"})
    await translation.async_load_integrations(hass, {"mobile_app"})
    hass.bus.async_fire("ping")
    await hass.async_block_till_done()


async def test_the_diagnostics_hold_counts_and_nothing_private(
    hass: HomeAssistant, home: None, hass_client: ClientSessionGenerator
) -> None:
    entry = _entry(
        hass,
        **{
            CONF_EXCLUDED_CHANNELS: ["notify.anna_tablet"],
            CONF_HIDDEN_TEXTS: ["hunter2"],
            CONF_PANEL_TITLE: "Our messages",
        },
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("ping")
    await hass.async_block_till_done(wait_background_tasks=True)

    assert await async_setup_component(hass, "diagnostics", {})

    answer = await (await hass_client()).get(f"/api/diagnostics/config_entry/{entry.entry_id}")

    text = await answer.text()
    assert [word for word in PRIVATE if word in text] == []
    diagnostics = json.loads(text)["data"]
    assert diagnostics["state"] == "loaded"
    options = diagnostics["options"]
    assert (options[CONF_EXCLUDED_CHANNELS], options[CONF_HIDDEN_TEXTS], options[CONF_PANEL_TITLE]) == (1, 1, True)
    assert options["retention_days"] == 90
    database = diagnostics["database"]
    assert database["files"][DATABASE_FILE] > 0
    assert database["content"]["schema_version"] == SCHEMA_VERSION
    assert database["content"]["notifications"] == {"notify": {"sent": 1}}
    assert diagnostics["internals"] == dict.fromkeys(ISSUES_INTERNALS, True)
    assert diagnostics["notify"] == {"entities": 0, "services": {"group": 1, "mobile_app": 1}}


def _execute(config_dir: Path, *statements: str) -> None:
    connection = sqlite3.connect(config_dir / DATABASE_FILE)
    for statement in statements:
        connection.execute(statement)
    connection.commit()
    connection.close()


async def _record(hass: HomeAssistant) -> MockConfigEntry:
    """Set up a journal with a notification."""
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.services.async_call("notify", "phone_anna", {"message": "Door open"}, blocking=True)
    await entry.runtime_data.store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


@pytest.mark.usefixtures("home")
async def test_a_source_or_status_that_damage_made_up_is_not_shown(hass: HomeAssistant, config_dir: Path) -> None:
    entry = await _record(hass)
    _execute(config_dir, "UPDATE notifications SET source = 'notify.anna', status = 'Anna'")

    content = (await async_get_config_entry_diagnostics(hass, entry))["database"]["content"]

    assert content["notifications"] == {"other": {"other": 1}}


@pytest.mark.usefixtures("home")
async def test_the_diagnostics_work_when_the_database_breaks_later(hass: HomeAssistant, config_dir: Path) -> None:
    entry = await _record(hass)
    _execute(config_dir, "DROP TABLE notification_archive")

    content = (await async_get_config_entry_diagnostics(hass, entry))["database"]["content"]

    assert content == {"error": "SQLITE_ERROR"}


@pytest.mark.usefixtures("home")
async def test_a_name_in_a_changed_internal_is_not_shown(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = _entry(hass)
    with monkeypatch.context() as patched:
        patched.setitem(hass.data["notify_services"], "phone_anna", [])

        diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["notify"]["services"] == {"group": 1, "mobile_app": 1}


async def test_an_option_the_diagnostics_do_not_know_is_left_out(hass: HomeAssistant) -> None:
    entry = _entry(hass, later_option="Anna")

    assert "later_option" not in (await async_get_config_entry_diagnostics(hass, entry))["options"]


async def test_the_diagnostics_work_while_the_journal_does_not(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    connection = sqlite3.connect(config_dir / DATABASE_FILE)
    connection.execute("CREATE TABLE notifications (rowid INTEGER PRIMARY KEY)")
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.commit()
    connection.close()
    entry = _entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["state"] == "setup_error"
    assert diagnostics["database"]["content"] is None
    assert diagnostics["database"]["files"][DATABASE_FILE] > 0
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_NEWER_DATABASE)
    assert issue is not None
    assert issue.translation_placeholders["error"].startswith(f"{DATABASE_FILE} has schema version")
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE) is None


async def test_the_repairs_tell_of_an_unusable_database_until_it_opens(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    (config_dir / DATABASE_FILE).mkdir()
    entry = _entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE)
    assert issue is not None
    assert issue.translation_placeholders["error"].startswith(f"{DATABASE_FILE} cannot be used")

    (config_dir / DATABASE_FILE).rmdir()
    _execute(config_dir, "CREATE TABLE notifications (id)", f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    assert not await hass.config_entries.async_reload(entry.entry_id)
    assert [issue for domain, issue in issue_registry.issues if domain == DOMAIN] == [ISSUE_NEWER_DATABASE]

    (config_dir / DATABASE_FILE).unlink()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert not [issue for domain, issue in issue_registry.issues if domain == DOMAIN]


@pytest.mark.parametrize(
    ("error", "told"),
    [
        (sqlite3.OperationalError("duplicate column name: replaces"), "duplicate column name: replaces"),
        (KeyError("Anna"), "KeyError"),
    ],
)
async def test_the_repairs_tell_of_an_error_while_opening(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    issue_registry: ir.IssueRegistry,
    error: Exception,
    told: str,
) -> None:
    async def fail(_: object) -> bool:
        raise error

    monkeypatch.setattr(store_module.NotificationStore, "async_open", fail)
    entry = _entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE)
    assert issue is not None
    assert issue.translation_placeholders == {"error": told}


@pytest.mark.usefixtures("home")
async def test_the_repairs_tell_of_an_error_while_reading_first(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    entry = await _record(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    _execute(config_dir, "ALTER TABLE notification_counts RENAME COLUMN failed TO lost")

    assert not await hass.config_entries.async_setup(entry.entry_id)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE)
    assert issue is not None
    assert "failed" in issue.translation_placeholders["error"]


@pytest.mark.parametrize("disable", [True, False])
async def test_a_journal_switched_off_or_removed_reports_nothing(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry, disable: bool
) -> None:
    (config_dir / DATABASE_FILE).mkdir()
    entry = _entry(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE).active

    if disable:
        await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    else:
        await hass.config_entries.async_remove(entry.entry_id)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_UNUSABLE_DATABASE)
    assert issue_registry.async_is_hidden(issue) if disable else issue is None


async def test_nothing_is_missing_where_nothing_uses_it(hass: HomeAssistant) -> None:
    assert check_internals(hass) == dict.fromkeys(ISSUES_INTERNALS)


def _no_traces(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.delitem(hass.data, DATA_TRACE)


def _other_buckets(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setitem(hass.data, DATA_TRACE, {"automation.door": {}})


def _no_runs(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    runs = {"1": SimpleNamespace(run_id="1")}
    patched.setitem(hass.data, DATA_TRACE, {"automation.door": SimpleNamespace(runs=runs, not_triggered=())})


def _summary_without_times(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setattr(ActionTrace, "as_short_dict", lambda _: {"state": "stopped"})


def _no_services(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.delitem(hass.data, "notify_services")


def _a_list_of_services(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setitem(hass.data, "notify_services", [])


def _no_list_of_services(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setitem(hass.data["notify_services"], "group", None)


def _group_without_members(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setitem(hass.data["notify_services"], "group", [SimpleNamespace(_service_name="family")])


def _members_named_otherwise(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    group = SimpleNamespace(_service_name="family", entities=[{"target_action": "phone_anna"}])
    patched.setitem(hass.data["notify_services"], "group", [group])


def _members_of_another_type(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    group = SimpleNamespace(_service_name="family", entities=[SimpleNamespace(action="phone_anna")])
    patched.setitem(hass.data["notify_services"], "group", [group])


def _phones_without_targets(hass: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.delattr(hass.data["notify_services"]["mobile_app"][0], "registered_targets")


def _reworded_timeout(_: HomeAssistant, patched: pytest.MonkeyPatch) -> None:
    patched.setattr(
        "custom_components.notification_journal.internals.async_get_cached_translations",
        lambda *_: {"component.mobile_app.exceptions.no_answer.message": "The push server did not answer"},
    )


@pytest.mark.parametrize(
    ("change", "name"),
    [
        (_no_traces, INTERNAL_TRACES),
        (_other_buckets, INTERNAL_TRACES),
        (_no_runs, INTERNAL_TRACES),
        (_summary_without_times, INTERNAL_TRACES),
        (_no_services, INTERNAL_NOTIFY),
        (_a_list_of_services, INTERNAL_NOTIFY),
        (_no_list_of_services, INTERNAL_NOTIFY),
        (_group_without_members, INTERNAL_NOTIFY),
        (_members_named_otherwise, INTERNAL_NOTIFY),
        (_members_of_another_type, INTERNAL_NOTIFY),
        (_phones_without_targets, INTERNAL_NOTIFY),
        (_reworded_timeout, INTERNAL_PUSH_ERRORS),
    ],
)
@pytest.mark.usefixtures("home")
async def test_the_repairs_tell_what_an_update_changed(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[HomeAssistant, pytest.MonkeyPatch], None],
    name: str,
) -> None:
    issues = ir.async_get(hass).issues
    hass.set_state(CoreState.starting)
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    with monkeypatch.context() as patched:
        change(hass, patched)
        assert not [issue for domain, issue in issues if domain == DOMAIN]

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()

        assert [issue for domain, issue in issues if domain == DOMAIN] == [ISSUES_INTERNALS[name]]
        await async_get_config_entry_diagnostics(hass, entry)

        # It costs the origin, the members or the kind of error, never the notification.
        await hass.services.async_call("notify", "phone_anna", {"message": "Door open"}, blocking=True)
        await hass.services.async_call("notify", "family", {"message": "Window open"}, blocking=True)
        await entry.runtime_data.store.async_flush()
        page = await entry.runtime_data.store.async_query(Query())
        sent = {(record.channel, record.message) for record in page.records}
        assert {("notify.phone_anna", "Door open"), ("notify.family", "Window open")} <= sent


async def test_the_report_of_a_changed_internal_goes_once_it_is_back(
    hass: HomeAssistant, home: None, issue_registry: ir.IssueRegistry
) -> None:
    traces = hass.data.pop(DATA_TRACE)
    assert await hass.config_entries.async_setup(_entry(hass).entry_id)
    await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, ISSUES_INTERNALS[INTERNAL_TRACES]) is not None

    hass.data[DATA_TRACE] = traces
    async_fire_time_changed(hass, dt_util.utcnow() + PURGE_INTERVAL)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert issue_registry.async_get_issue(DOMAIN, ISSUES_INTERNALS[INTERNAL_TRACES]) is None


@pytest.mark.usefixtures("home")
async def test_a_trace_restored_after_a_restart_is_as_expected(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket = hass.data[DATA_TRACE]["automation.anna_door"]
    (run_id, trace), *_ = bucket.runs.items()
    stored = json.loads(json.dumps(trace.as_dict(), cls=ExtendedJSONEncoder))
    with monkeypatch.context() as patched:
        patched.setitem(bucket.runs, run_id, RestoredTrace(stored))

        assert check_internals(hass)[INTERNAL_TRACES] is True


async def test_an_ignored_report_stays_ignored_while_no_trace_is_kept(
    hass: HomeAssistant, home: None, monkeypatch: pytest.MonkeyPatch, issue_registry: ir.IssueRegistry
) -> None:
    entry = _entry(hass)
    issue = ISSUES_INTERNALS[INTERNAL_TRACES]
    with monkeypatch.context() as patched:
        patched.delitem(hass.data, DATA_TRACE)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        ir.async_ignore_issue(hass, DOMAIN, issue, True)

        patched.setitem(hass.data, DATA_TRACE, {})
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    ignored = issue_registry.async_get_issue(DOMAIN, issue)
    assert ignored is not None
    assert ignored.dismissed_version is not None


async def test_removing_the_integration_removes_its_reports(
    hass: HomeAssistant, home: None, monkeypatch: pytest.MonkeyPatch, issue_registry: ir.IssueRegistry
) -> None:
    entry = _entry(hass)
    with monkeypatch.context() as patched:
        patched.delitem(hass.data, DATA_TRACE)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert issue_registry.async_get_issue(DOMAIN, ISSUES_INTERNALS[INTERNAL_TRACES]) is not None

    await hass.config_entries.async_remove(entry.entry_id)

    assert not [issue for domain, issue in issue_registry.issues if domain == DOMAIN]
