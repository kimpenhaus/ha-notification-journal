"""Tests of a database that is damaged or cannot be used: what is set aside, what stays and what the user is told."""

import asyncio
import os
import re
import shutil
import sqlite3
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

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

from custom_components.notification_journal import IMPORT_BEFORE, async_setup_entry
from custom_components.notification_journal import store as store_module
from custom_components.notification_journal.const import (
    DATABASE_FILE,
    DEFAULT_OPTIONS,
    DOMAIN,
    ISSUE_DAMAGED_DATABASE,
    ISSUE_REBUILT_DATABASE,
)
from custom_components.notification_journal.models import (
    NotificationRecord,
    Origin,
    OriginKind,
    Recipient,
    RecipientKind,
    Status,
)
from custom_components.notification_journal.store import (
    SCHEMA_VERSION,
    NotificationStore,
    Query,
    UnavailableError,
    set_aside_damaged,
)

from .test_migrations import _old_database

PAGE = 4096
ANNA = Recipient(kind=RecipientKind.PERSON, id="person.anna", name="Anna", user_id="user-anna")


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
        recipients=[ANNA],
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


def _change(path: Path, *statements: str) -> None:
    connection = sqlite3.connect(path)
    for statement in statements:
        connection.execute(statement)
    connection.commit()
    connection.close()


def _set_version(path: Path, version: int) -> None:
    _change(path, f"PRAGMA user_version = {version}")


def _garbage_header(path: Path) -> None:
    with path.open("r+b") as file:
        file.write(b"garbage!" * 20)


def _garbage_pages(path: Path, name: str = "notifications") -> None:
    """Overwrite a page of a table or index, which SQLite notices only when it reads it."""
    connection = sqlite3.connect(path)
    root = connection.execute("SELECT rootpage FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
    connection.close()
    with path.open("r+b") as file:
        file.seek((root - 1) * PAGE)
        file.write(b"\xa5" * PAGE)


DAMAGES = [_garbage_header, _garbage_pages]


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

    target, rebuilt = set_aside_damaged(str(path))

    assert not rebuilt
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
    monkeypatch.setattr(store_module, "_rebuild", lambda *_: False)

    name = set_aside_damaged(str(path)).file.name

    assert _names(path.parent) == {name, f"{name}-wal", f"{name}-shm"}


async def test_a_rebuilt_journal_waits_until_the_wal_is_gone(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    await _journal(path, 3)
    _write(Path(f"{path}-wal"), b"wal")
    rename = Path.rename

    def refuse(self: Path, target: str) -> Path:
        if self.name.endswith("-wal"):
            raise PermissionError(13, "Permission denied")
        return rename(self, target)

    with monkeypatch.context() as patched:
        patched.setattr(store_module, "_damage", lambda _: "damaged")
        patched.setattr(store_module, "_rebuild", lambda source, target: bool(shutil.copy(source, target)))
        patched.setattr(Path, "rename", refuse)
        with pytest.raises(UnavailableError):
            set_aside_damaged(str(path))
    (damaged,) = _names(path.parent, "*.damaged-*")
    assert _names(path.parent) == {"journal.db-wal", "journal.db.rebuilt", damaged}

    assert set_aside_damaged(str(path)) == (path.parent / damaged, True)

    assert _names(path.parent) == {"journal.db", damaged, f"{damaged}-wal"}
    assert len(await _messages(path)) == 3


def _schema(path: Path) -> set[tuple[str, str, str]]:
    connection = sqlite3.connect(path)
    objects = set(connection.execute("SELECT type, name, sql FROM sqlite_master"))
    connection.close()
    return objects


async def _counted(store: NotificationStore) -> int:
    """Return how many notifications the statistics count, over all time."""
    return sum(row[2] for row in (await store.async_statistics(None, (0, 4e9), (0, 0))).rows)


def _leaves(path: Path, name: str) -> list[slice]:
    """Return where the pages with the entries of a table or index are in the file, in their order."""
    connection = sqlite3.connect(path)
    root = connection.execute("SELECT rootpage FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
    connection.close()
    content = _read(path)

    def below(number: int) -> Iterator[slice]:
        place = slice((number - 1) * PAGE, number * PAGE)
        page = content[place]
        # An inner page: its cells start with the number of a child, the last child is in its header.
        if page[0] in (2, 5):
            for at in range(12, 12 + 2 * int.from_bytes(page[3:5]), 2):
                cell = int.from_bytes(page[at : at + 2])
                yield from below(int.from_bytes(page[cell : cell + 4]))
            yield from below(int.from_bytes(page[8:12]))
        else:
            yield place

    return list(below(root))


INDEXES = [
    "sqlite_autoindex_notifications_1",
    "notifications_time",
    "notifications_tag",
    "notification_users",
    "notification_users_user",
    "notifications_fts_data",
    "notifications_fts_idx",
    "notifications_fts_content",
    "notifications_fts_docsize",
    "notifications_fts_config",
]


async def _whole(path: Path, records: int) -> None:
    """Check that a journal has all its records and counts, and can be searched, written and purged."""
    store = NotificationStore(str(path))
    assert not await store.async_open()
    found = (await store.async_query(Query(text="message 1"))).records
    assert "r1" in {record.id for record in found}
    assert await _counted(store) == records
    assert (await store.async_query(Query(archived=True, archive_user_id="sam"))).total == 1
    assert (await store.async_query(Query(user_id="user-anna"))).total == records
    store.add(_record(records))
    await store.async_flush()
    assert await store.async_purge(1, 1, 2) == records
    await store.async_close()
    assert store_module._check(str(path)) is None


async def _archived_journal(path: Path) -> None:
    await _journal(path)
    store = NotificationStore(str(path))
    await store.async_open()
    await store.async_set_archived(["r2"], "sam", archived=True, visible_to=None)
    await store.async_close()


@pytest.mark.parametrize("index", INDEXES)
async def test_a_journal_with_a_damaged_index_is_rebuilt(path: Path, index: str) -> None:
    await _archived_journal(path)
    _garbage_pages(path, index)
    damaged = _read(path)

    target, rebuilt = set_aside_damaged(str(path))

    assert rebuilt
    assert _read(target) == damaged
    assert _names(path.parent) == {path.name, target.name}
    await _whole(path, 200)


async def test_a_journal_whose_index_misses_a_row_is_rebuilt(path: Path) -> None:
    await _archived_journal(path)
    connection = sqlite3.connect(path)
    root, sql = connection.execute(
        "SELECT rootpage, sql FROM sqlite_master WHERE name = 'notifications_time'"
    ).fetchone()
    connection.close()
    _change(path, "PRAGMA writable_schema = ON", "DELETE FROM sqlite_master WHERE name = 'notifications_time'")
    _change(path, "UPDATE notifications SET time = time + 1 WHERE id = 'r5'")
    _change(
        path,
        "PRAGMA writable_schema = ON",
        f"INSERT INTO sqlite_master VALUES ('index', 'notifications_time', 'notifications', {root}, '{sql}')",
    )

    assert set_aside_damaged(str(path)).rebuilt

    await _whole(path, 200)


@pytest.mark.parametrize(
    "value",
    [
        "message = CAST(x'ff' AS TEXT)",
        "error = CAST(x'ff' AS TEXT)",
        "answers = '{'",
        "status = 'lost'",
        """origin = '{"kind": "unknown", "name": ["a"]}'""",
        "origin = '{}'",
        "recipients = '[1]'",
        "inner_calls = '{'",
        "time = 1e300",
    ],
)
async def test_a_damaged_notification_is_left_out_of_a_rebuilt_journal(path: Path, value: str) -> None:
    await _journal(path, 5)
    _change(
        path,
        f"UPDATE notifications SET {value} WHERE id = 'r4'",
        "INSERT INTO notification_archive SELECT rowid, 'sam', 0 FROM notifications WHERE id = 'r4'",
    )
    _garbage_pages(path, "notifications_fts_data")

    assert set_aside_damaged(str(path)).rebuilt

    assert len(await _messages(path)) == 4
    store = NotificationStore(str(path))
    await store.async_open()
    store.add(replace(_record(9), recipients=[]))
    await store.async_flush()
    assert "r9" not in {record.id for record in (await store.async_query(Query(user_id="user-anna"))).records}
    assert (await store.async_query(Query(archived=True, archive_user_id="sam"))).total == 0
    await store.async_close()


@pytest.mark.parametrize("table", ["notification_archive", "notification_counts"])
async def test_a_damaged_archive_or_statistics_cost_no_notification(path: Path, table: str) -> None:
    await _archived_journal(path)
    _garbage_pages(path, table)

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    everywhere = [Query(archive_user_id="sam", archived=archived) for archived in (False, True)]
    assert sum([(await store.async_query(query)).total for query in everywhere]) == 200
    assert await _counted(store) == 200 or table == "notification_counts"
    await store.async_close()


async def test_damaged_statistics_are_left_out(path: Path) -> None:
    await _journal(path, 3)
    _change(path, "INSERT INTO notification_counts (user_id, slot, origin) VALUES ('', 5, CAST(x'ff' AS TEXT))")
    _garbage_pages(path, "notifications_time")

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert await _counted(store) == 3
    await store.async_close()


async def test_a_journal_without_a_readable_notification_starts_anew(path: Path) -> None:
    await _journal(path, 3)
    _change(path, "DROP TRIGGER notifications_delete", "DELETE FROM notifications")
    _garbage_pages(path, "notifications_fts_data")

    assert not set_aside_damaged(str(path)).rebuilt

    assert path.name not in _names(path.parent)


async def test_a_notification_stored_twice_is_rebuilt_once(path: Path) -> None:
    await _journal(path, 3)
    unique = ("' id TEXT NOT NULL UNIQUE'", "' id TEXT NOT NULL'")
    schema = "UPDATE sqlite_master SET sql = replace(sql, {}, {}) WHERE name = 'notifications'"
    index = "sqlite_autoindex_notifications_1"
    _change(
        path,
        "PRAGMA writable_schema = ON",
        schema.format(*unique),
        f"DELETE FROM sqlite_master WHERE name = '{index}'",
    )
    _change(path, "UPDATE notifications SET id = 'r1' WHERE id = 'r2'")
    _change(
        path,
        "PRAGMA writable_schema = ON",
        schema.format(*reversed(unique)),
        f"INSERT INTO sqlite_master VALUES ('index', '{index}', 'notifications', 3, NULL)",
    )

    assert set_aside_damaged(str(path)).rebuilt

    assert len(await _messages(path)) == 2


async def test_a_notification_with_damaged_json_is_left_out(path: Path) -> None:
    await _journal(path, 3)
    _change(path, """UPDATE notifications SET data = '{"data": {"tag": "garage"}}' WHERE id = 'r1'""")
    content = _read(path)
    assert content.count(b'{"data": {"tag"') == 1
    _write(path, content.replace(b'{"data": {"tag"', b'X"data": {"tag"'))

    assert set_aside_damaged(str(path)).rebuilt

    assert len(await _messages(path)) == 2


def _garbage(path: Path, place: slice) -> None:
    content = bytearray(_read(path))
    content[place] = b"\xa5" * PAGE
    _write(path, bytes(content))


@pytest.mark.parametrize("index", [None, "notifications_time", "notifications_fts_docsize"])
async def test_a_damaged_page_costs_only_its_own_notifications(
    path: Path, index: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    await _archived_journal(path)
    _garbage(path, _leaves(path, "notifications")[1])
    if index:
        _garbage_pages(path, index)

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    everywhere = [Query(archive_user_id="sam", archived=archived) for archived in (False, True)]
    kept, archived = [(await store.async_query(query)).total for query in everywhere]
    assert archived == 1
    assert 190 <= kept + archived < 200
    assert f"Could read {kept + archived} of 200 notifications" in caplog.text
    assert await _counted(store) == 200
    await store.async_close()
    assert store_module._check(str(path)) is None


async def test_notifications_lost_with_the_indexes_are_logged(path: Path, caplog: pytest.LogCaptureFixture) -> None:
    await _journal(path)
    _garbage(path, _leaves(path, "notifications")[1])
    for index in ("notifications_time", "notifications_fts_docsize"):
        _garbage_pages(path, index)

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert 190 <= (await store.async_query(Query())).total < 200
    await store.async_close()
    assert "Could not read all of the table notifications" in caplog.text


async def test_a_journal_cut_short_keeps_what_is_left(path: Path) -> None:
    await _journal(path)
    os.truncate(path, len(_read(path)) // 2)

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    assert not await store.async_open()
    assert 0 < (await store.async_query(Query())).total < 200
    await store.async_close()
    assert store_module._check(str(path)) is None


@pytest.mark.parametrize("lost", [0, -1])
async def test_notifications_between_damaged_pages_are_kept(path: Path, lost: int) -> None:
    await _journal(path, 2000)
    table = _leaves(path, "notifications")
    places = [table[1], table[-2]]
    # Of each index the first or last page and one in the middle, so neither direction reads past them.
    for index in ("notifications_time", "notifications_fts_docsize"):
        leaves = _leaves(path, index)
        places += [leaves[lost], leaves[len(leaves) // 2]]
    for place in places:
        _garbage(path, place)

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query())).total >= 1980
    await store.async_close()


async def test_a_misplaced_page_does_not_hide_the_notifications_it_numbers(path: Path) -> None:
    await _journal(path, 400)
    table = _leaves(path, "notifications")
    content = bytearray(_read(path))
    # Entries of the search index with the same rowids, then a damaged page before the notifications themselves.
    content[table[1]] = content[_leaves(path, "notifications_fts_docsize")[0]]
    content[table[2]] = b"\xa5" * PAGE
    _write(path, bytes(content))

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query())).total >= 380
    await store.async_close()


async def test_a_rowid_only_damage_can_cause_does_not_hold_the_rebuild(path: Path) -> None:
    await _journal(path)
    _change(
        path,
        "INSERT INTO notifications_fts (rowid, title) VALUES (9223372036854775807, 'x'), (-9223372036854775808, 'x')",
    )
    _garbage(path, _leaves(path, "notifications")[1])

    async with asyncio.timeout(20):
        assert (await asyncio.to_thread(set_aside_damaged, str(path))).rebuilt


@pytest.mark.parametrize(
    "value",
    [
        "message = CAST(x'ff' AS TEXT)",
        "recipients = '[{'",
        "origin = '{'",
        "inner_calls = '{'",
        "status_by = '{'",
        "answers = '{'",
        "replaces = '{'",
    ],
)
async def test_a_damaged_text_is_found_although_the_database_is_sound(path: Path, value: str) -> None:
    await _journal(path, 5)
    _change(path, f"UPDATE notifications SET {value} WHERE id = 'r4'")

    assert set_aside_damaged(str(path)).rebuilt

    assert len(await _messages(path)) == 4
    assert set_aside_damaged(str(path)) is None


async def test_a_text_stored_as_a_blob_becomes_text(path: Path) -> None:
    """Earlier versions stored a title given as bytes like this, and the panel could not show it."""
    await _journal(path, 5)
    _change(path, "UPDATE notifications SET title = CAST('Door' AS BLOB) WHERE id = 'r4'")

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert {record.title for record in (await store.async_query(Query())).records} == {"Garage", "Door"}
    await store.async_close()
    assert set_aside_damaged(str(path)) is None


async def test_a_value_of_another_version_is_no_damage(path: Path) -> None:
    await _journal(path, 5)
    _change(path, "UPDATE notifications SET status = 'postponed' WHERE id = 'r4'")

    assert set_aside_damaged(str(path)) is None


async def _long_message(path: Path) -> int:
    """Fill a journal and return where a page is that holds nothing but a part of one long message."""
    await _journal(path, 150)
    _change(path, "UPDATE notifications SET message = printf('%.*c', 9000, 'y') WHERE id = 'r70'")
    content = _read(path)
    return next(at for at in range(0, len(content), PAGE) if content[at + 4 : at + PAGE] == b"y" * (PAGE - 4))


async def test_a_journal_cut_within_a_page_is_rebuilt(path: Path) -> None:
    os.truncate(path, await _long_message(path) + 100)

    assert set_aside_damaged(str(path)).rebuilt

    assert await _messages(path)


def _varint(value: int) -> bytes:
    """Encode a number as SQLite stores lengths."""
    groups = [value >> shift & 0x7F for shift in range(28, -1, -7)]
    return bytes([*(group | 0x80 for group in groups[:-1]), groups[-1]])


# SQLite reports the first as out of memory, and the second as over its limit for a text.
@pytest.mark.parametrize(("length", "text"), [(2**32 - 1, None), (1_500_000_000, 1_400_000_000)])
async def test_a_damaged_length_costs_only_its_page(path: Path, length: int, text: int | None) -> None:
    await _journal(path)
    content = bytearray(_read(path))
    place = _leaves(path, "notifications")[1]
    leaf = content[place]
    # A row: its length, its rowid, the size of its header, and the types of its values, for a text with its length.
    cell = int.from_bytes(leaf[8:10])
    row = _varint(length)
    if text:
        row += leaf[cell + 2 : cell + 4] + bytes([0, 17, 7, 25, 39, 25]) + _varint(2 * text + 13)
    leaf[cell : cell + len(row)] = row
    content[place] = leaf
    _write(path, bytes(content))

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert 190 <= (await store.async_query(Query())).total < 200
    await store.async_close()


async def test_a_rebuilt_journal_is_not_larger_than_the_damaged_one(path: Path) -> None:
    await _journal(path, 1000)
    _garbage(path, _leaves(path, "notifications")[1])

    damaged, _ = set_aside_damaged(str(path))

    assert len(_read(path)) <= len(_read(damaged))


async def test_an_index_the_disk_does_not_give_costs_no_notification(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _journal(path)
    _garbage(path, _leaves(path, "notifications")[1])
    connect = sqlite3.connect

    class Failing(sqlite3.Connection):
        def execute(self, sql: str, *args: object) -> sqlite3.Cursor:
            if "INDEXED BY notifications_time" in sql:
                error = sqlite3.OperationalError("disk I/O error")
                error.sqlite_errorcode = sqlite3.SQLITE_IOERR
                raise error
            return super().execute(sql, *args)

    with monkeypatch.context() as patched:
        patched.setattr(store_module.sqlite3, "connect", lambda *args: connect(*args, factory=Failing))
        with pytest.raises(UnavailableError):
            set_aside_damaged(str(path))

    assert _names(path.parent) == {path.name}


async def test_a_damaged_part_of_a_long_message_costs_only_that_notification(path: Path) -> None:
    page = await _long_message(path)
    _garbage(path, slice(page, page + PAGE))

    assert set_aside_damaged(str(path)).rebuilt

    messages = await _messages(path)
    assert not any("y" in message for message in messages)
    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query())).total == 149
    await store.async_close()


async def test_a_damaged_row_does_not_take_a_sound_one_with_its_rowid(path: Path) -> None:
    await _journal(path, 150)
    connection = sqlite3.connect(path)
    (docsize,) = connection.execute("SELECT rootpage FROM sqlite_master WHERE name = 'notifications_fts_docsize'")
    connection.close()
    content = bytearray(_read(path))
    content[_leaves(path, "notifications")[0]] = content[(docsize[0] - 1) * PAGE :][:PAGE]
    _write(path, bytes(content))

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query())).total > 100
    await store.async_close()


async def test_a_damaged_row_does_not_give_its_users_to_a_sound_one(path: Path) -> None:
    await _journal(path, 150)
    _change(path, """UPDATE notifications SET origin = '{"kind": "unknown", "name": "abcd"}'""")
    content = bytearray(_read(path))
    first, second = _leaves(path, "notifications")[:2]
    # An older state of the second page in the first one's place, with the same rowids.
    content[first] = content[second].replace(b'"abcd"', b'["ab"]').replace(b"user-anna", b"user-evil")
    assert b"user-evil" in content[first]
    _write(path, bytes(content))

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query(user_id="user-anna"))).total > 100
    assert (await store.async_query(Query(user_id="user-evil"))).total == 0
    await store.async_close()


async def test_a_search_index_of_an_unknown_format_is_rebuilt(path: Path) -> None:
    await _archived_journal(path)
    _change(path, "UPDATE notifications_fts_config SET v = 0 WHERE k = 'version'")

    assert set_aside_damaged(str(path)).rebuilt

    await _whole(path, 200)


@pytest.mark.parametrize(
    ("name", "damaged"),
    [
        (b"INDEX notification_counts_slot", b"INDEX n0tification_counts_slot"),
        (b"TABLE notification_archive", b"TABLE n0tification_archive"),
        (b"rowid INTEGER PRIMARY KEY", b"rowid INTMGER PRIMARY KEY"),
        # SQLite quotes this one in an error Python cannot decode.
        (b"notification_archive", b"notification\xffarchive"),
    ],
)
async def test_a_damaged_schema_is_not_copied(path: Path, name: bytes, damaged: bytes) -> None:
    await _journal(path)
    _write(path, _read(path).replace(name, damaged, 1))

    assert set_aside_damaged(str(path)).rebuilt

    fresh = path.with_name("fresh.db")
    await _journal(fresh, 0)
    assert _schema(path) == _schema(fresh)
    store = NotificationStore(str(path))
    await store.async_open()
    assert (await store.async_query(Query(user_id="user-anna"))).total == 200
    await store.async_close()


async def test_a_damaged_schema_and_a_damaged_page_cost_only_that_page(path: Path) -> None:
    await _journal(path)
    _garbage(path, _leaves(path, "notifications")[1])
    _write(path, _read(path).replace(b"rowid INTEGER PRIMARY KEY", b"rowid INTMGER PRIMARY KEY", 1))

    assert set_aside_damaged(str(path)).rebuilt

    assert await _messages(path)


async def test_lost_notifications_are_logged(path: Path, caplog: pytest.LogCaptureFixture) -> None:
    await _journal(path, 5)
    _change(path, "DROP TRIGGER notifications_delete", "DELETE FROM notifications WHERE id IN ('r1', 'r2')")
    _garbage_pages(path, "notifications_time")

    assert set_aside_damaged(str(path)).rebuilt

    assert "Could read 3 of 5 notifications" in caplog.text


async def test_the_statistics_outlive_the_last_notification(path: Path) -> None:
    await _journal(path, 3)
    _change(path, "DELETE FROM notifications")
    _garbage_pages(path, "notifications_time")

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    await store.async_open()
    assert await _counted(store) == 3
    await store.async_close()


async def test_two_setups_at_once_rebuild_a_journal_once(path: Path) -> None:
    await _archived_journal(path)
    _garbage_pages(path, "notifications_time")

    results = await asyncio.gather(*(asyncio.to_thread(set_aside_damaged, str(path)) for _ in range(2)))

    assert sorted(result is None for result in results) == [False, True]
    await _whole(path, 200)


async def test_an_old_journal_with_a_damaged_index_is_rebuilt_and_migrated(path: Path) -> None:
    _old_database(path, 1, status="partial", error="Gone")
    _garbage_pages(path, "notifications_fts_data")

    assert set_aside_damaged(str(path)).rebuilt

    store = NotificationStore(str(path))
    assert not await store.async_open()
    assert [record.message for record in (await store.async_query(Query(text="kept"))).records] == ["Kept"]
    await store.async_close()


async def test_a_journal_that_does_not_fit_twice_stays_until_the_next_try(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _archived_journal(path)
    _garbage_pages(path, "notifications_time")
    with monkeypatch.context() as patched:
        _small_disk(patched, 20)
        with pytest.raises(UnavailableError):
            set_aside_damaged(str(path))
    assert _names(path.parent) == {path.name}

    assert set_aside_damaged(str(path)).rebuilt
    await _whole(path, 200)


async def test_a_rebuilt_journal_is_used_although_the_damaged_one_is_gone(path: Path) -> None:
    await _journal(Path(f"{path}.rebuilt"), 3)
    _write(Path(f"{path}-wal"), b"wal")

    assert set_aside_damaged(str(path)) is None

    assert _names(path.parent) == {path.name}
    assert len(await _messages(path)) == 3


async def test_a_read_error_that_passes_costs_no_rebuilt_journal(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    await _journal(Path(f"{path}.rebuilt"), 3)
    results = ["Tree 2 page 2: unable to get the page. error code=266", None]
    monkeypatch.setattr(store_module, "_check", lambda _: results.pop(0))

    set_aside_damaged(str(path))

    assert len(await _messages(path)) == 3


async def test_half_a_rebuilt_journal_is_not_used(path: Path) -> None:
    _write(Path(f"{path}.rebuilt"), b"half" * 2000)
    _write(Path(f"{path}.damaged-20270101-000000"), b"damaged")

    assert set_aside_damaged(str(path)) is None

    assert await _messages(path) == []


async def test_nothing_is_copied_without_room_for_it(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    await _journal(path)
    _garbage_pages(path, "notifications_time")
    monkeypatch.setattr(store_module.shutil, "disk_usage", lambda _: SimpleNamespace(free=1000))
    monkeypatch.setattr(store_module, "_rebuild", None)

    with pytest.raises(UnavailableError, match="it is damaged, and rebuilding it needs"):
        set_aside_damaged(str(path))

    assert _names(path.parent) == {path.name}


async def test_what_a_crash_left_of_a_rebuilt_journal_is_removed(path: Path) -> None:
    await _journal(path, 3)
    _write(Path(f"{path}.rebuilt"), b"half")

    assert set_aside_damaged(str(path)) is None

    assert _names(path.parent) == {path.name}
    assert len(await _messages(path)) == 3


async def test_a_rebuilt_journal_a_crash_kept_from_its_place_is_used(path: Path) -> None:
    await _journal(Path(f"{path}.rebuilt"), 3)
    for time in ("20260101-000000", "20270101-000000"):
        _write(Path(f"{path}.damaged-{time}"), b"damaged")

    assert set_aside_damaged(str(path)) == (Path(f"{path}.damaged-20270101-000000"), True)

    assert len(await _messages(path)) == 3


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
    name = set_aside_damaged(str(path)).file.name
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


async def test_a_failing_purge_does_not_keep_a_damaged_database(path: Path, freezer: FrozenDateTimeFactory) -> None:
    await _journal(path)
    _garbage_header(path)
    name = set_aside_damaged(str(path)).file.name
    await _journal(path)
    _garbage_pages(path)
    store = NotificationStore(str(path))
    await store.async_open()

    freezer.tick(timedelta(days=31))
    with pytest.raises(sqlite3.DatabaseError):
        await store.async_purge(30, 1000, 2)

    await store.async_close()
    assert name not in _names(path.parent)


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, options=DEFAULT_OPTIONS)
    entry.add_to_hass(hass)
    return entry


async def _damaged_setup(hass: HomeAssistant, config_dir: Path, name: str = "notifications") -> MockConfigEntry:
    await _journal(config_dir / DATABASE_FILE)
    _garbage_pages(config_dir / DATABASE_FILE, name)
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


async def test_the_repairs_say_that_a_journal_was_rebuilt(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    entry = await _damaged_setup(hass, config_dir, "notifications_fts_data")

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_REBUILT_DATABASE) is not None
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE) is None
    assert IMPORT_BEFORE not in entry.data
    assert (await entry.runtime_data.store.async_query(Query())).total == 200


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
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_REBUILT_DATABASE) is not None


async def test_removing_the_integration_removes_damaged_databases(
    hass: HomeAssistant, config_dir: Path, issue_registry: ir.IssueRegistry
) -> None:
    entry = await _damaged_setup(hass, config_dir)
    assert await hass.config_entries.async_unload(entry.entry_id)
    _garbage_header(config_dir / DATABASE_FILE)
    _write(config_dir / f"{DATABASE_FILE}.rebuilt", b"half")

    await hass.config_entries.async_remove(entry.entry_id)

    assert not _names(config_dir, f"{DATABASE_FILE}*")
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_DAMAGED_DATABASE) is None


async def test_removing_the_integration_while_it_rebuilds_leaves_no_report(
    hass: HomeAssistant, config_dir: Path, monkeypatch: pytest.MonkeyPatch, issue_registry: ir.IssueRegistry
) -> None:
    await _journal(config_dir / DATABASE_FILE, 1)
    checking, removing, removed = asyncio.Event(), threading.Event(), threading.Event()

    def damaged(_: str) -> str:
        hass.loop.call_soon_threadsafe(checking.set)
        removing.wait(5)
        return "damaged"

    def remove(path: str) -> None:
        removing.set()
        store_module.remove_database(path)
        removed.set()

    rebuild = store_module._rebuild

    def slow_rebuild(*args: object) -> bool:
        # A removal that did not wait would be done by now.
        removed.wait(0.3)
        return rebuild(*args)

    monkeypatch.setattr(store_module, "_damage", damaged)
    monkeypatch.setattr(store_module, "_rebuild", slow_rebuild)
    monkeypatch.setattr("custom_components.notification_journal.remove_database", remove)
    entry = _entry(hass)
    setup = asyncio.create_task(async_setup_entry(hass, entry))
    async with asyncio.timeout(5):
        await checking.wait()
        setup.cancel()
        with pytest.raises(asyncio.CancelledError):
            await setup
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert not _names(config_dir, f"{DATABASE_FILE}*")
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_REBUILT_DATABASE) is None
