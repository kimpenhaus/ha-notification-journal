"""Tests of a database that is damaged or cannot be used: what is set aside, what stays and what the user is told."""

import asyncio
import os
import re
import sqlite3
import threading
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.notification_journal import async_setup_entry
from custom_components.notification_journal import store as store_module
from custom_components.notification_journal.const import (
    DATABASE_FILE,
    DEFAULT_OPTIONS,
    DOMAIN,
    ISSUE_DAMAGED_DATABASE,
)
from custom_components.notification_journal.models import NotificationRecord, Origin, OriginKind, Status
from custom_components.notification_journal.store import (
    SCHEMA_VERSION,
    NotificationStore,
    Query,
    UnavailableError,
    set_aside_damaged,
)

PAGE = 4096


@pytest.fixture
def mock_recorder_before_hass(async_setup_recorder_instance) -> None:
    """Let the recorder start before Home Assistant, as the test of the import needs it."""


def _record(number: int) -> NotificationRecord:
    return NotificationRecord(
        id=f"r{number}",
        time=dt_util.utcnow() - timedelta(minutes=number),
        source="notify",
        channel="notify.phone",
        title="Garage",
        message=f"Message {number} " + "x" * 500,
        data=None,
        recipients=[],
        origin=Origin(OriginKind.UNKNOWN),
        context_id="c",
        status=Status.SENT,
    )


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """Where the journal of a test without Home Assistant is."""
    return tmp_path / "journal.db"


async def _journal(path: Path, records: int = 200) -> None:
    store = NotificationStore(str(path))
    await store.async_open()
    for number in range(records):
        store.add(_record(number))
    await store.async_close()


def _set_version(path: Path, version: int) -> None:
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version = {version}")
    connection.close()


def _garbage_header(path: Path) -> None:
    with path.open("r+b") as file:
        file.write(b"garbage!" * 20)


def _truncated(path: Path) -> None:
    os.truncate(path, path.stat().st_size // 2)


def _garbage_pages(path: Path) -> None:
    """Overwrite pages of the notifications, which SQLite notices only when it reads them."""
    connection = sqlite3.connect(path)
    root = connection.execute("SELECT rootpage FROM sqlite_master WHERE name = 'notifications'").fetchone()[0]
    connection.close()
    with path.open("r+b") as file:
        file.seek((root - 1) * PAGE)
        file.write(b"\xa5" * PAGE)


def _garbage_schema(path: Path) -> None:
    """Damage the name of a table, which SQLite then quotes in an error Python cannot decode."""
    with path.open("r+b") as file:
        file.seek(file.read(PAGE).index(b"notification_archive") + 12)
        file.write(b"\xff")


DAMAGES = [_garbage_header, _truncated, _garbage_pages, _garbage_schema]


def _small_disk(monkeypatch: pytest.MonkeyPatch, pages: int) -> None:
    """Let SQLite report a full disk once a database has this many pages."""
    connect = sqlite3.connect

    def limited(*args, **kwargs) -> sqlite3.Connection:
        connection = connect(*args, **kwargs)
        connection.execute(f"PRAGMA max_page_count = {pages}")
        return connection

    monkeypatch.setattr(store_module.sqlite3, "connect", limited)


def _read(path: Path) -> bytes:
    return path.read_bytes()


def _write(path: Path, content: bytes) -> None:
    path.write_bytes(content)


def _names(folder: Path, pattern: str = "*") -> set[str]:
    return {path.name for path in folder.glob(pattern)}


async def _messages(path: Path) -> list[str]:
    """Open a journal, which has to work, and return its messages."""
    store = NotificationStore(str(path))
    await store.async_open()
    records = (await store.async_query(Query())).records
    await store.async_close()
    return [record.message for record in records]


@pytest.mark.parametrize("damage", DAMAGES)
async def test_a_damaged_database_is_set_aside(
    path: Path, damage: Callable[[Path], None], caplog: pytest.LogCaptureFixture
) -> None:
    await _journal(path)
    damage(path)
    damaged = _read(path)

    target = set_aside_damaged(str(path))

    assert re.fullmatch(r"journal\.db\.damaged-\d{8}-\d{6}", target.name)
    assert _read(target) == damaged
    assert _names(path.parent) == {target.name}
    assert f"moved it to {target}" in caplog.text
    await _journal(path, 1)
    assert len(await _messages(path)) == 1


async def test_a_sound_database_stays(path: Path) -> None:
    await _journal(path, 3)

    assert set_aside_damaged(str(path)) is None

    assert len(await _messages(path)) == 3


def test_nothing_is_set_aside_on_first_setup(path: Path) -> None:
    assert set_aside_damaged(str(path)) is None


def test_the_wal_goes_with_the_damaged_database(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").write_bytes(b"x")
    # The check itself may remove the made-up WAL.
    monkeypatch.setattr(store_module, "_damage", lambda _: "damaged")

    name = set_aside_damaged(str(path)).name

    assert _names(path.parent) == {name, f"{name}-wal", f"{name}-shm"}


async def test_a_wal_that_cannot_be_renamed_does_not_reach_the_new_database(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = NotificationStore(str(path))
    await store.async_open()
    store.add(_record(1))
    await store.async_flush()
    wal = _read(Path(f"{path}-wal"))
    await store.async_close()
    _write(Path(f"{path}-wal"), wal)
    rename = Path.rename

    def refuse(self: Path, target: str) -> Path:
        if self.name.endswith("-wal"):
            raise PermissionError(13, "Permission denied")
        return rename(self, target)

    monkeypatch.setattr(store_module, "_damage", lambda _: "damaged")
    monkeypatch.setattr(Path, "rename", refuse)

    assert set_aside_damaged(str(path)) is not None

    assert await _messages(path) == []


async def test_an_old_damaged_database_is_set_aside_too(path: Path) -> None:
    await _journal(path)
    _set_version(path, SCHEMA_VERSION - 1)
    _garbage_pages(path)

    assert set_aside_damaged(str(path)) is not None


async def test_a_damaged_database_of_a_newer_version_stays(path: Path) -> None:
    await _journal(path)
    _set_version(path, SCHEMA_VERSION + 1)
    _garbage_pages(path)

    assert set_aside_damaged(str(path)) is None


def test_a_database_that_cannot_be_opened_stays(path: Path) -> None:
    path.mkdir()

    with pytest.raises(UnavailableError):
        set_aside_damaged(str(path))

    assert path.is_dir()


async def test_a_read_error_that_passes_sets_nothing_aside(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    await _journal(path, 3)
    results = ["Tree 2 page 2: unable to get the page. error code=266", None]
    monkeypatch.setattr(store_module, "_check", lambda _: results.pop(0))

    assert set_aside_damaged(str(path)) is None

    assert not results


@pytest.mark.parametrize("step", ["_read_through", "rename"])
async def test_a_damaged_database_that_cannot_be_read_or_renamed_stays(
    path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    await _journal(path)
    _garbage_pages(path)

    def fail(*_: object) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(Path if step == "rename" else store_module, step, fail)
    with pytest.raises(UnavailableError):
        set_aside_damaged(str(path))

    assert _names(path.parent, "*.db*") >= {path.name}
    assert not _names(path.parent, "*.damaged-*")


@pytest.mark.parametrize("pages", [1, 2, 5, 10, 15])
async def test_a_new_database_that_did_not_fit_is_created_on_the_next_try(
    path: Path, monkeypatch: pytest.MonkeyPatch, pages: int
) -> None:
    store = NotificationStore(str(path))
    with monkeypatch.context() as patched:
        _small_disk(patched, pages)
        with pytest.raises(UnavailableError):
            await store.async_open()
    await store.async_close()

    store = NotificationStore(str(path))
    assert await store.async_open()
    await store.async_close()


async def test_a_migration_step_that_fails_is_not_tried_again(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    await _journal(path, 3)
    _set_version(path, SCHEMA_VERSION - 1)

    def fail(_: sqlite3.Connection) -> None:
        error = sqlite3.OperationalError("database or disk is full")
        error.sqlite_errorcode = sqlite3.SQLITE_FULL
        raise error

    monkeypatch.setitem(store_module.MIGRATIONS, SCHEMA_VERSION, (fail,))
    store = NotificationStore(str(path))
    with pytest.raises(sqlite3.OperationalError):
        await store.async_open()
    await store.async_close()


async def test_a_damaged_database_is_removed_after_the_retention(path: Path, freezer: FrozenDateTimeFactory) -> None:
    await _journal(path)
    _garbage_header(path)
    name = set_aside_damaged(str(path)).name
    others = {path.name, "journal.db.damaged-mine"}
    for file in (f"{name}-wal", "journal.db.damaged-mine"):
        _write(path.parent / file, b"")
    store = NotificationStore(str(path))
    await store.async_open()

    freezer.tick(timedelta(days=29))
    await store.async_purge(30, 1000, 2)
    assert {name, f"{name}-wal"} <= _names(path.parent)

    freezer.tick(timedelta(days=2))
    await store.async_purge(30, 1000, 2)
    await store.async_close()
    assert _names(path.parent) == others


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)
    return entry


async def _damaged_setup(hass: HomeAssistant, config_dir: Path) -> MockConfigEntry:
    await _journal(config_dir / DATABASE_FILE)
    _garbage_pages(config_dir / DATABASE_FILE)
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def test_the_new_journal_imports_from_the_recorder(recorder_mock, hass: HomeAssistant, config_dir: Path) -> None:
    hass.bus.async_fire(
        EVENT_CALL_SERVICE,
        {"domain": "notify", "service": "phone", "service_data": {"message": "Still in the recorder"}},
        context=Context(),
    )
    await async_wait_recording_done(hass)

    store = (await _damaged_setup(hass, config_dir)).runtime_data.store

    await store.async_flush()
    assert [record.message for record in (await store.async_query(Query())).records] == ["Still in the recorder"]


async def test_the_repairs_name_the_damaged_file_until_confirmed(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    assert await async_setup_component(hass, "repairs", {})
    await _damaged_setup(hass, config_dir)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE)
    assert issue is not None
    assert issue.is_persistent
    (file,) = _names(config_dir, "*.damaged-*")
    assert issue.translation_placeholders == {"file": file}

    flows = repairs_flow_manager(hass)
    form = await flows.async_init(DOMAIN, context={"issue_id": ISSUE_DAMAGED_DATABASE})
    assert form["type"] is FlowResultType.FORM
    assert form["description_placeholders"] == {"file": file}
    done = await flows.async_configure(form["flow_id"], {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE) is None


async def test_an_ignored_report_comes_back_with_the_next_damage(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    entry = await _damaged_setup(hass, config_dir)
    ir.async_ignore_issue(hass, DOMAIN, ISSUE_DAMAGED_DATABASE, True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    _garbage_header(config_dir / DATABASE_FILE)

    assert await hass.config_entries.async_setup(entry.entry_id)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE)
    assert issue is not None
    assert issue.dismissed_version is None


async def test_setup_is_tried_again_while_the_database_is_locked(
    hass: HomeAssistant, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = config_dir / DATABASE_FILE
    await _journal(path, 3)
    connect = sqlite3.connect
    monkeypatch.setattr(store_module.sqlite3, "connect", lambda *args, **kwargs: connect(*args, **kwargs, timeout=0))
    lock = connect(path)
    lock.execute("PRAGMA journal_mode = DELETE")
    lock.execute("BEGIN EXCLUSIVE")
    entry = _entry(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    lock.close()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert len((await entry.runtime_data.store.async_query(Query())).records) == 3
    assert not _names(config_dir, "*.damaged-*")


async def test_opening_is_tried_again_while_a_reader_holds_the_database(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _journal(path, 3)
    connect = sqlite3.connect
    monkeypatch.setattr(store_module.sqlite3, "connect", lambda *args, **kwargs: connect(*args, **kwargs, timeout=0))
    reader = connect(path)
    reader.execute("PRAGMA journal_mode = DELETE")
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM notifications").fetchall()

    assert set_aside_damaged(str(path)) is None
    store = NotificationStore(str(path))
    with pytest.raises(UnavailableError):
        await store.async_open()
    await store.async_close()
    reader.close()

    assert len(await _messages(path)) == 3


async def test_damage_is_reported_where_no_new_database_can_be_created(
    hass: HomeAssistant, config_dir: Path, monkeypatch: pytest.MonkeyPatch, issue_registry: ir.IssueRegistry
) -> None:
    await _journal(config_dir / DATABASE_FILE)
    _garbage_header(config_dir / DATABASE_FILE)
    entry = _entry(hass)
    with monkeypatch.context() as patched:
        _small_disk(patched, 5)
        assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    assert await hass.config_entries.async_reload(entry.entry_id)

    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE)
    assert issue is not None
    assert {issue.translation_placeholders["file"]} == _names(config_dir, "*.damaged-*")


async def test_damage_is_reported_where_the_setup_is_cancelled_meanwhile(
    hass: HomeAssistant, config_dir: Path, monkeypatch: pytest.MonkeyPatch, issue_registry: ir.IssueRegistry
) -> None:
    await _journal(config_dir / DATABASE_FILE, 1)
    checking, reported, cancelled = asyncio.Event(), asyncio.Event(), threading.Event()

    @callback
    def report(_: Event) -> None:
        reported.set()

    hass.bus.async_listen(ir.EVENT_REPAIRS_ISSUE_REGISTRY_UPDATED, report)

    def damaged(_: str) -> str:
        hass.loop.call_soon_threadsafe(checking.set)
        cancelled.wait(5)
        return "damaged"

    monkeypatch.setattr(store_module, "_damage", damaged)
    setup = asyncio.create_task(async_setup_entry(hass, _entry(hass)))
    async with asyncio.timeout(5):
        await checking.wait()
        setup.cancel()
        with pytest.raises(asyncio.CancelledError):
            await setup
        cancelled.set()
        await reported.wait()
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE) is not None


async def test_removing_the_integration_removes_damaged_databases(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    entry = await _damaged_setup(hass, config_dir)
    assert await hass.config_entries.async_unload(entry.entry_id)
    _garbage_header(config_dir / DATABASE_FILE)

    await hass.config_entries.async_remove(entry.entry_id)

    assert not _names(config_dir, f"{DATABASE_FILE}*")
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE) is None
