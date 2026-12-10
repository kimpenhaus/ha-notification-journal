"""Tests of the versioned schema migrations."""

import json
import logging
import os
import sqlite3
import time
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.notification_journal.const import DATABASE_FILE, DEFAULT_OPTIONS, DOMAIN
from custom_components.notification_journal.store import (
    MIGRATION_COPY_DAYS,
    SCHEMA_VERSION,
    NewerSchemaError,
    NotificationStore,
    Query,
)

SCHEMA_1 = """
CREATE TABLE notifications (
    rowid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, time REAL NOT NULL, source TEXT NOT NULL,
    channel TEXT NOT NULL, title TEXT, message TEXT NOT NULL, data TEXT, recipients TEXT NOT NULL,
    origin TEXT NOT NULL, origin_kind TEXT NOT NULL, origin_entity_id TEXT, context_id TEXT NOT NULL,
    status TEXT NOT NULL, error TEXT, grp TEXT, inner_calls TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE notification_users (
    notification INTEGER NOT NULL REFERENCES notifications (rowid) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    PRIMARY KEY (notification, user_id)
) WITHOUT ROWID;
CREATE VIRTUAL TABLE notifications_fts USING fts5 (title, message, channel, people, origin);
"""
ARCHIVE = """
CREATE TABLE notification_archive (
    notification INTEGER NOT NULL REFERENCES notifications (rowid) ON DELETE CASCADE,
    user_id TEXT NOT NULL, time REAL NOT NULL, PRIMARY KEY (notification, user_id)
) WITHOUT ROWID;
"""
ORIGIN = '{"kind": "unknown", "entity_id": null, "name": null, "trace_key": null, "run_id": null, "user_id": null}'


def _old_database(path: Path, version: int, status: str = "sent", error: str | None = None) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA_1 + (ARCHIVE if version >= 2 else ""))
    connection.execute(
        "INSERT INTO notifications VALUES (1, 'old', ?, 'notify', 'notify.phone', 'Old', 'Kept', NULL, '[]', ?,"
        " 'unknown', NULL, 'c', ?, ?, NULL, '[]')",
        (time.time() - 60, ORIGIN, status, error),
    )
    connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()


def _columns(path: Path) -> set[str]:
    connection = sqlite3.connect(path)
    try:
        return {row[1] for row in connection.execute("PRAGMA table_info(notifications)")}
    finally:
        connection.close()


def _counts(path: Path) -> list[tuple[str, str, int, int]]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT user_id, origin, notifications, failed FROM notification_counts").fetchall()
    finally:
        connection.close()


def _version(path: Path) -> int:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()


def _backups(folder: Path) -> list[Path]:
    return list(folder.glob("*.bak-*"))


async def test_new_database_gets_the_current_schema(tmp_path: Path) -> None:
    store = NotificationStore(str(tmp_path / "new.db"))
    await store.async_open()
    await store.async_close()

    assert _version(tmp_path / "new.db") == SCHEMA_VERSION
    assert {"source_ref", "status_time", "status_by", "answers", "origin_key"} <= _columns(tmp_path / "new.db")
    assert not _backups(tmp_path)


@pytest.mark.parametrize("version", [1, 2])
async def test_old_database_is_migrated_after_a_backup(tmp_path: Path, version: int) -> None:
    path = tmp_path / "old.db"
    _old_database(path, version)

    store = NotificationStore(str(path))
    await store.async_open()
    records = (await store.async_query(Query())).records
    await store.async_set_archived(["old"], "user", archived=True, visible_to=None)
    await store.async_close()

    assert [r.message for r in records] == ["Kept"]
    assert records[0].answers == []
    assert _version(path) == SCHEMA_VERSION
    assert {"source_ref", "status_time", "status_by", "answers", "origin_key"} <= _columns(path)
    assert _counts(path) == [("", "unknown", 1, 0)]
    backup = tmp_path / f"old.db.bak-v{version}"
    assert _version(backup) == version
    assert "source_ref" not in _columns(backup)


async def test_database_of_a_newer_version_is_left_untouched(tmp_path: Path) -> None:
    path = tmp_path / "newer.db"
    _old_database(path, 2)
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.commit()
    connection.close()
    before = path.read_bytes()

    store = NotificationStore(str(path))
    with pytest.raises(NewerSchemaError):
        await store.async_open()
    await store.async_close()

    assert path.read_bytes() == before
    assert "source_ref" not in _columns(path)


async def test_setup_fails_on_a_newer_database(hass: HomeAssistant, config_dir: Path) -> None:
    connection = sqlite3.connect(config_dir / DATABASE_FILE)
    connection.executescript(SCHEMA_1)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.commit()
    connection.close()
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_migration_adds_missing_schema_objects(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    _old_database(path, 1)

    store = NotificationStore(str(path))
    await store.async_open()
    await store.async_close()

    connection = sqlite3.connect(path)
    try:
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
    finally:
        connection.close()
    assert {"notifications_delete", "notifications_time", "notification_users_user"} <= names


def _copy(folder: Path, name: str, days_old: float) -> Path:
    path = folder / name
    path.write_bytes(b"copy")
    stamp = time.time() - days_old * 86400
    os.utime(path, (stamp, stamp))
    return path


async def _open_and_close(path: Path) -> None:
    store = NotificationStore(str(path))
    await store.async_open()
    await store.async_close()


async def test_copies_of_earlier_migrations_are_removed(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "journal.db"
    await _open_and_close(path)
    first = _copy(tmp_path, "journal.db.bak-v1", days_old=40)
    second = _copy(tmp_path, "journal.db.bak-v2", days_old=20)
    latest = _copy(tmp_path, "journal.db.bak-v10", days_old=1)

    with caplog.at_level(logging.DEBUG):
        await _open_and_close(path)

    assert not first.exists()
    assert not second.exists()
    assert latest.exists()
    assert f"Removed {first}" in caplog.text


async def test_copy_of_the_latest_migration_is_removed_after_the_grace_period(tmp_path: Path) -> None:
    path = tmp_path / "journal.db"
    await _open_and_close(path)
    young = _copy(tmp_path, "journal.db.bak-v3", days_old=MIGRATION_COPY_DAYS - 1)

    await _open_and_close(path)
    assert young.exists()

    stamp = time.time() - (MIGRATION_COPY_DAYS + 1) * 86400
    os.utime(young, (stamp, stamp))
    await _open_and_close(path)
    assert not young.exists()


async def test_copy_made_by_a_migration_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    _old_database(path, 1)
    earlier = _copy(tmp_path, "old.db.bak-v0", days_old=1)

    await _open_and_close(path)

    assert _backups(tmp_path) == [tmp_path / "old.db.bak-v1"]
    assert not earlier.exists()


async def test_other_files_are_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "journal.db"
    await _open_and_close(path)
    others = [
        _copy(tmp_path, name, days_old=100)
        for name in ("other.db.bak-v1", "journal.db.bak-v1-journal", "journal.db.bak-vX", "journal.db.bak")
    ]

    await _open_and_close(path)

    assert all(other.exists() for other in others)


async def test_failed_notifications_count_after_the_step_to_version_6(tmp_path: Path) -> None:
    path = tmp_path / "v5.db"
    _old_database(path, 2, status="failed")
    await _open_and_close(path)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("ALTER TABLE notification_counts DROP COLUMN failed")
        connection.execute("ALTER TABLE notifications DROP COLUMN resent_from")
        connection.execute("ALTER TABLE notifications DROP COLUMN unconfirmed")
        connection.execute("ALTER TABLE notifications DROP COLUMN counts_as")
        connection.execute("ALTER TABLE notifications DROP COLUMN replaces")
        connection.execute("PRAGMA user_version = 5")
    connection.close()

    await _open_and_close(path)

    assert _counts(path) == [("", "unknown", 1, 1)]
    assert _version(path) == SCHEMA_VERSION


async def test_a_failed_notification_of_an_old_journal_counts_once(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    _old_database(path, 2, status="failed")

    await _open_and_close(path)

    assert _counts(path) == [("", "unknown", 1, 1)]


def _tag_plan(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM notifications WHERE json_extract(data, '$.data.tag') = 'door'"
        ).fetchall()
    finally:
        connection.close()
    return " ".join(row[-1] for row in rows)


async def test_tag_lookup_uses_the_index_after_the_step_to_version_7(tmp_path: Path) -> None:
    path = tmp_path / "v6.db"
    _old_database(path, 2)
    await _open_and_close(path)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("DROP INDEX notifications_tag")
        connection.execute("ALTER TABLE notifications DROP COLUMN unconfirmed")
        connection.execute("ALTER TABLE notifications DROP COLUMN counts_as")
        connection.execute("ALTER TABLE notifications DROP COLUMN replaces")
        connection.execute("PRAGMA user_version = 6")
    connection.close()
    assert "notifications_tag" not in _tag_plan(path)

    await _open_and_close(path)

    assert "USING INDEX notifications_tag" in _tag_plan(path)
    assert _version(path) == SCHEMA_VERSION


TIMEOUT = "Timeout sending notification to Anna's phone"


def _member(channel: str, error: str | None) -> dict:
    return {"channel": channel, "recipients": [], "context_id": "c", "error": error, "group": False}


async def test_timed_out_pushes_become_unconfirmed_in_the_step_to_version_8(tmp_path: Path) -> None:
    path = tmp_path / "v7.db"
    _old_database(path, 2, status="failed", error=TIMEOUT)
    connection = sqlite3.connect(path)
    with connection:
        for rowid, record_id, status, ben in (
            (2, "partly", "partial", "Error sending notification to Ben"),
            (3, "family", "partial", None),
        ):
            calls = json.dumps([_member("notify.phone_anna", TIMEOUT), _member("notify.phone_ben", ben)])
            connection.execute(
                "INSERT INTO notifications VALUES (?, ?, ?, 'notify', 'notify.family', 'Old', 'Kept', NULL, '[]', ?,"
                " 'unknown', NULL, 'c', ?, NULL, 'notify.family', ?)",
                (rowid, record_id, time.time() - 60, ORIGIN, status, calls),
            )
    connection.close()

    await _open_and_close(path)

    connection = sqlite3.connect(path)
    try:
        rows = connection.execute("SELECT id, status, unconfirmed, inner_calls FROM notifications ORDER BY rowid")
        stored = {
            record_id: (status, unconfirmed, [call.get("unconfirmed") for call in json.loads(calls)])
            for record_id, status, unconfirmed, calls in rows
        }
    finally:
        connection.close()
    assert stored == {
        "old": ("unconfirmed", 1, []),
        "partly": ("mixed", 0, [True, False]),
        "family": ("mixed", 0, [True, False]),
    }
    assert _counts(path) == [("", "unknown", 3, 1)]
    assert _version(path) == SCHEMA_VERSION


async def test_partly_failed_becomes_mixed_in_the_step_to_version_9(tmp_path: Path) -> None:
    path = tmp_path / "v8.db"
    await _open_and_close(path)
    connection = sqlite3.connect(path)
    with connection:
        for record_id, status in (("partly", "partial"), ("failed", "failed")):
            connection.execute(
                "INSERT INTO notifications (id, time, source, channel, title, message, recipients, origin,"
                " origin_kind, context_id, status, inner_calls) VALUES (?, ?, 'notify', 'notify.family', 'Old', 'Kept',"
                " '[]', ?, 'unknown', 'c', ?, '[]')",
                (record_id, time.time() - 60, ORIGIN, status),
            )
        connection.execute("ALTER TABLE notifications DROP COLUMN counts_as")
        connection.execute("ALTER TABLE notifications DROP COLUMN replaces")
        connection.execute("PRAGMA user_version = 8")
    connection.close()

    await _open_and_close(path)

    connection = sqlite3.connect(path)
    try:
        stored = dict(connection.execute("SELECT id, status FROM notifications"))
    finally:
        connection.close()
    assert stored == {"partly": "mixed", "failed": "failed"}
    assert _version(path) == SCHEMA_VERSION


async def test_groups_take_the_status_of_their_devices_in_the_step_to_version_10(tmp_path: Path) -> None:
    path = tmp_path / "v9.db"
    _old_database(path, 2, status="mixed")
    connection = sqlite3.connect(path)
    with connection:
        for rowid, record_id, status, anna, ben in (
            (2, "unsure", "unconfirmed", TIMEOUT, None),
            (3, "twice", "mixed", "Error sending notification to Anna", None),
            (4, "partly", "mixed", "Error sending notification to Anna", "Error sending notification to Ben"),
        ):
            calls = [_member("notify.phone_anna", anna), _member("notify.phone_ben", ben)]
            if record_id == "twice":
                calls.append(_member("notify.phone_anna", None))
            if anna == TIMEOUT:
                calls[0]["unconfirmed"] = True
            connection.execute(
                "INSERT INTO notifications VALUES (?, ?, ?, 'notify', 'notify.family', 'Old', 'Kept', NULL, '[]', ?,"
                " 'unknown', NULL, 'c', ?, NULL, 'notify.family', ?)",
                (rowid, record_id, time.time() - 60, ORIGIN, status, json.dumps(calls)),
            )
    connection.close()

    await _open_and_close(path)

    connection = sqlite3.connect(path)
    try:
        stored = {
            record_id: (status, counted)
            for record_id, status, counted in connection.execute(
                "SELECT id, status, counts_as FROM notifications WHERE inner_calls != '[]'"
            )
        }
    finally:
        connection.close()
    assert stored == {"unsure": ("mixed", "unconfirmed"), "twice": ("sent", None), "partly": ("failed", "failed")}
    # Counted as failed before: the row of _old_database, "twice" and "partly"; "twice" no longer is.
    assert _counts(path) == [("", "unknown", 4, 2)]
    assert _version(path) == SCHEMA_VERSION


async def test_a_notification_replaces_none_after_the_step_to_version_11(tmp_path: Path) -> None:
    path = tmp_path / "v10.db"
    _old_database(path, 2)
    await _open_and_close(path)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("ALTER TABLE notifications DROP COLUMN replaces")
        connection.execute("PRAGMA user_version = 10")
    connection.close()

    await _open_and_close(path)

    store = NotificationStore(str(path))
    await store.async_open()
    try:
        page = await store.async_query(Query())
    finally:
        await store.async_close()
    assert [record.replaces for record in page.records] == [[]]
    assert _version(path) == SCHEMA_VERSION
