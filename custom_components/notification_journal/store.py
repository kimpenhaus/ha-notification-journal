"""Keep the recorded notifications in an SQLite database of their own."""

from __future__ import annotations

import asyncio
import errno
import json
import logging
import re
import shutil
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from collections.abc import AsyncIterator, Callable, Collection, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import asynccontextmanager, closing, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any, NamedTuple

from homeassistant.util import dt as dt_util

from .const import GROUP_LOG_WINDOW, INTEGRATION_KEY_PREFIX, PUSH_WINDOW
from .models import (
    ABSENT,
    EVERYONE,
    Answer,
    Call,
    NotificationRecord,
    Origin,
    Status,
    answer_from_dict,
    call_from_dict,
    can_replace,
    counts_as,
    device_states,
    members,
    origin_from_dict,
    recipient_from_dict,
    timed_out,
)
from .origin import origin_key
from .statistics import (
    ALL,
    COUNT_COLUMNS,
    COUNTS_SCHEMA,
    SLOT,
    UPSERT_COUNTS,
    ZERO,
    Counts,
    contributions,
    counts_of,
    difference,
    slot_of,
    views_of,
    year_start,
)

_LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = 11
VISIBLE_TO_USER = f"rowid IN (SELECT notification FROM notification_users WHERE user_id IN (?, '{EVERYONE}'))"
BACKUP_PAUSE_LIMIT = 1800
MIGRATION_COPY_DAYS = 7
ORIGIN_KEY_OF_ROW = (
    f"coalesce(origin_entity_id, '{INTEGRATION_KEY_PREFIX}' || json_extract(origin, '$.integration'), origin_kind)"
)
"""`origin.origin_key` of a stored row, to fill `origin_key` in migration 5."""
USERS_OF_ROW = "(SELECT group_concat(user_id, char(31)) FROM notification_users WHERE notification = n.rowid)"
"""Needs the row aliased as `n`; `_users_of` splits what it returns."""
TAG_OF_ROW = "json_extract(data, '$.data.tag')"
"""The Companion app's tag of a stored row; a query must spell it the same to use the index on it."""
TAG_SENT_BACK = (
    f"CASE WHEN json_type(data, '$.data.tag') IN ('text', 'integer') THEN CAST({TAG_OF_ROW} AS TEXT) ELSE '' END"
)
"""The tag of a stored row as Android sends it back with an answer, a number as text; empty where it has none."""
TAG_INDEX = (
    f"CREATE INDEX IF NOT EXISTS notifications_tag ON notifications ({TAG_OF_ROW}) WHERE {TAG_OF_ROW} IS NOT NULL"
)
FAILED_ROW = f"counts_as = '{Status.FAILED}'"
"""A row that counts as failed (`NotificationRecord.counts_as`)."""
UNCONFIRMED_ROW = f"counts_as = '{Status.UNCONFIRMED}'"
"""A row that went unconfirmed where nothing failed, as a whole or on a device of its mixed group."""
FAILED_ROW_ANY_VERSION = "status IN ('failed', 'mixed', 'partial')"
"""What counted as failed in the steps before version 10, when a mixed group always had a failed member; they also run
on databases from before version 9, which renamed `partial`."""

_batched: ContextVar[bool] = ContextVar("notification_journal_batched", default=False)
"""Read where a change is submitted or reported: a write finishes in the worker thread, whose context never has it."""


def archived_by(archived: bool) -> str:
    """Return the SQL condition for the rows a user archived, or for the others."""
    return f"rowid {'IN' if archived else 'NOT IN'} (SELECT notification FROM notification_archive WHERE user_id = ?)"


def _users_of(value: str | None) -> list[str]:
    return value.split("\x1f") if value else []


SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    rowid INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    time REAL NOT NULL,
    source TEXT NOT NULL,
    channel TEXT NOT NULL,
    title TEXT,
    message TEXT NOT NULL,
    data TEXT,
    recipients TEXT NOT NULL,
    origin TEXT NOT NULL,
    origin_kind TEXT NOT NULL,
    origin_entity_id TEXT,
    context_id TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    grp TEXT,
    inner_calls TEXT NOT NULL DEFAULT '[]',
    source_ref TEXT,
    status_time REAL,
    status_by TEXT,
    answers TEXT NOT NULL DEFAULT '[]',
    origin_key TEXT NOT NULL DEFAULT '',
    resent_from TEXT,
    unconfirmed INTEGER NOT NULL DEFAULT 0,
    counts_as TEXT,
    replaces TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS notifications_time ON notifications (time);
CREATE INDEX IF NOT EXISTS notifications_origin ON notifications (origin_entity_id);
CREATE INDEX IF NOT EXISTS notifications_origin_key ON notifications (origin_key, time);
CREATE TABLE IF NOT EXISTS notification_users (
    notification INTEGER NOT NULL REFERENCES notifications (rowid) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    PRIMARY KEY (notification, user_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS notification_users_user ON notification_users (user_id);
CREATE TABLE IF NOT EXISTS notification_archive (
    notification INTEGER NOT NULL REFERENCES notifications (rowid) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    time REAL NOT NULL,
    PRIMARY KEY (notification, user_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS notification_archive_user ON notification_archive (user_id);
CREATE INDEX IF NOT EXISTS notifications_source_ref ON notifications (source, source_ref) WHERE source_ref IS NOT NULL;
CREATE VIRTUAL TABLE IF NOT EXISTS notifications_fts USING fts5 (title, message, channel, people, origin);
CREATE TRIGGER IF NOT EXISTS notifications_delete AFTER DELETE ON notifications BEGIN
    DELETE FROM notifications_fts WHERE rowid = old.rowid;
END;
""" + "".join(f"{statement};\n" for statement in (TAG_INDEX, *COUNTS_SCHEMA))


def _fill_counts(db: sqlite3.Connection) -> None:
    """Count the notifications already stored as they are counted when they arrive.

    The rows come in order of time and the counts of a quarter hour are written once the next one starts, so the
    memory needed stays the same however large the journal is.
    """
    rows = db.execute(
        f"""SELECT time, origin_key, json_array_length(data, '$.data.actions') > 0, answers, {USERS_OF_ROW},
               {FAILED_ROW_ANY_VERSION}
           FROM notifications n ORDER BY time"""
    )
    totals: defaultdict[tuple[str, int, str], list[int]] = defaultdict(lambda: list(ZERO))
    current = None
    for sent, key, buttons, answers, users, failed in rows:
        slot = slot_of(sent)
        if slot != current:
            db.executemany(UPSERT_COUNTS, [(*row, *values) for row, values in totals.items()])
            totals.clear()
            current = slot
        stored_answers = [answer_from_dict(a) for a in json.loads(answers)]
        views = contributions(_users_of(users), bool(buttons), stored_answers, bool(failed))
        for view, counts in views.items():
            total = totals[(view, slot, key)]
            for index, value in enumerate(counts):
                total[index] += value
    db.executemany(UPSERT_COUNTS, [(*row, *values) for row, values in totals.items()])


def _count_failed(db: sqlite3.Connection) -> None:
    """A journal older than version 5 got the counts with this column, already filled, in the step to version 5."""
    if "failed" in {row[1] for row in db.execute("PRAGMA table_info(notification_counts)")}:
        return
    db.execute("ALTER TABLE notification_counts ADD COLUMN failed INTEGER NOT NULL DEFAULT 0")
    failed: Counter[tuple[str, int, str]] = Counter()
    for sent, key, users in db.execute(
        f"SELECT time, origin_key, {USERS_OF_ROW} FROM notifications n WHERE {FAILED_ROW_ANY_VERSION}"
    ):
        for view in views_of(_users_of(users)):
            failed[(view, slot_of(sent), key)] += 1
    column = COUNT_COLUMNS.index("failed")
    db.executemany(
        UPSERT_COUNTS,
        [(*row, *(count if i == column else 0 for i in range(len(ZERO)))) for row, count in failed.items()],
    )


def _restate(db: sqlite3.Connection, where: str, *, before_10: bool) -> None:
    """Derive the status of the rows `where` selects anew from their errors; those that no longer count as failed leave
    the failed counts.

    Before version 10 (`before_10`, the step to version 8), the pushes the push server did not confirm in time are
    marked first, and every failed, partial and mixed row counts as failed, as it did then; from version 10 on, a group
    whose devices were each sent is sent, and a row counts by `counts_as`.
    """
    uncounted: list[tuple[str, int, str]] = []
    rows = db.execute(
        f"SELECT rowid, time, origin_key, status, error, unconfirmed, inner_calls, {USERS_OF_ROW} FROM notifications n "
        f"WHERE {where}"
    ).fetchall()
    for rowid, sent, key, before, error, stored_unconfirmed, inner_calls, users in rows:
        stored = [call_from_dict(c) for c in json.loads(inner_calls)]
        calls, unconfirmed = stored, bool(stored_unconfirmed)
        if before_10:
            calls = [replace(c, unconfirmed=True) if not c.group and timed_out(c.error) else c for c in stored]
            unconfirmed = timed_out(error)
        if (status := _status(error, unconfirmed, calls) or (None if before_10 else Status.SENT)) is None:
            continue
        if status != before or calls != stored:
            db.execute(
                "UPDATE notifications SET status = ?, unconfirmed = ?, inner_calls = ? WHERE rowid = ?",
                (status.value, unconfirmed, _calls_json(calls), rowid),
            )
        counted = status in (Status.FAILED, Status.MIXED) if before_10 else counts_as(status, calls) is Status.FAILED
        if before in (Status.FAILED, Status.MIXED, "partial") and not counted:
            uncounted.extend((view, slot_of(sent), key) for view in views_of(_users_of(users)))
    db.executemany(
        "UPDATE notification_counts SET failed = failed - 1 "
        "WHERE user_id = ? AND slot = ? AND origin = ? AND failed > 0",
        uncounted,
    )


def _mark_unconfirmed(db: sqlite3.Connection) -> None:
    """Make the pushes the push server did not confirm in time, which were recorded as failed, unconfirmed (version
    8)."""
    _restate(db, FAILED_ROW_ANY_VERSION, before_10=True)


def _derive_from_devices(db: sqlite3.Connection) -> None:
    """Derive the status of each group from the states of its devices, and what each notification counts as (version
    10): a device reached twice has the best state of its calls, and devices in different states make it mixed, also
    where none failed."""
    _restate(db, f"status IN ('{Status.UNCONFIRMED}', '{Status.MIXED}') AND inner_calls != '[]'", before_10=False)
    db.execute(
        f"UPDATE notifications SET counts_as = status WHERE status IN ('{Status.FAILED}', '{Status.UNCONFIRMED}')"
    )
    rows = db.execute(f"SELECT rowid, inner_calls FROM notifications WHERE status = '{Status.MIXED}'").fetchall()
    db.executemany(
        "UPDATE notifications SET counts_as = ? WHERE rowid = ?",
        [(counts_as(Status.MIXED, [call_from_dict(c) for c in json.loads(calls)]), rowid) for rowid, calls in rows],
    )


Migration = str | Callable[[sqlite3.Connection], None]

MIGRATIONS: dict[int, tuple[Migration, ...]] = {
    2: (
        """CREATE TABLE notification_archive (
            notification INTEGER NOT NULL REFERENCES notifications (rowid) ON DELETE CASCADE,
            user_id TEXT NOT NULL,
            time REAL NOT NULL,
            PRIMARY KEY (notification, user_id)
        ) WITHOUT ROWID""",
        "CREATE INDEX notification_archive_user ON notification_archive (user_id)",
    ),
    3: (
        "ALTER TABLE notifications ADD COLUMN source_ref TEXT",
        "ALTER TABLE notifications ADD COLUMN status_time REAL",
        "ALTER TABLE notifications ADD COLUMN status_by TEXT",
        "CREATE INDEX notifications_source_ref ON notifications (source, source_ref) WHERE source_ref IS NOT NULL",
    ),
    4: ("ALTER TABLE notifications ADD COLUMN answers TEXT NOT NULL DEFAULT '[]'",),
    5: (
        "ALTER TABLE notifications ADD COLUMN origin_key TEXT NOT NULL DEFAULT ''",
        f"UPDATE notifications SET origin_key = {ORIGIN_KEY_OF_ROW}",
        "CREATE INDEX notifications_origin_key ON notifications (origin_key, time)",
        *COUNTS_SCHEMA,
        _fill_counts,
    ),
    6: (_count_failed, "ALTER TABLE notifications ADD COLUMN resent_from TEXT"),
    7: (TAG_INDEX,),
    8: ("ALTER TABLE notifications ADD COLUMN unconfirmed INTEGER NOT NULL DEFAULT 0", _mark_unconfirmed),
    9: (f"UPDATE notifications SET status = '{Status.MIXED}' WHERE status = 'partial'",),
    10: ("ALTER TABLE notifications ADD COLUMN counts_as TEXT", _derive_from_devices),
    11: ("ALTER TABLE notifications ADD COLUMN replaces TEXT NOT NULL DEFAULT '[]'",),
}
"""The steps from the previous schema version to each version; a new version adds its step here."""
FIRST_COLUMNS = 17
"""How many columns `notifications` had in version 1; the later ones were each added at the end."""
ADDED_COLUMNS = (None, None, None, "[]", "", None, 0, None, "[]")
"""What a row of an older version has in the columns added since, for `_copy_rows`."""
STATUS_COLUMN = 13
JSON_COLUMNS = (7, 8, 9, 16, 19, 20, 25)
ROWID_GAP = 100_000
"""How many rowids in a row may be missing among the known ones to be tried one by one; damage may invent any."""
ROWID_EDGE = 1000
"""How many rowids to try before the first and behind the last known one, more than a page of an index holds."""
UNREADABLE = (
    ArithmeticError,
    AttributeError,
    LookupError,
    OSError,
    TypeError,
    ValueError,
    sqlite3.InterfaceError,
    sqlite3.ProgrammingError,
)
"""What copying a row with damaged values may raise."""


COPY_SUFFIX = ".bak-v"
"""The suffix of a copy made before a migration, followed by the version it was."""
COMPANIONS = ("-wal", "-shm")
"""The suffixes of the files SQLite keeps beside a database."""
DAMAGED_SUFFIX = ".damaged-"
"""The suffix of a damaged database set aside, followed by when that was (`DAMAGED_TIME`)."""
DAMAGED_TIME = "%Y%m%d-%H%M%S"
"""In local time; as text, an earlier time sorts before a later one."""
REBUILT_SUFFIX = ".rebuilt"
"""The suffix of the database rebuilt from a damaged one until it takes its place."""
DAMAGED = {
    sqlite3.SQLITE_CORRUPT,
    sqlite3.SQLITE_NOTADB,
    # A damaged length beyond the limit of a text.
    sqlite3.SQLITE_TOOBIG,
}
READ_ERRORS = (sqlite3.DatabaseError, MemoryError)
"""What reading a damaged database may raise; `_failed_with` tells them apart."""
UNAVAILABLE = {
    sqlite3.SQLITE_BUSY,
    sqlite3.SQLITE_CANTOPEN,
    sqlite3.SQLITE_FULL,
    sqlite3.SQLITE_IOERR,
    sqlite3.SQLITE_LOCKED,
    sqlite3.SQLITE_PERM,
    sqlite3.SQLITE_READONLY,
}
"""What keeps SQLite from using a database whose content may be fine."""


def _migration_copy(database: Path) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(database.name)}{re.escape(COPY_SUFFIX)}(\d+)")


def _damaged_file(database: Path) -> re.Pattern[str]:
    """Match a damaged database set aside, with the WAL and SHM files that went with it."""
    return re.compile(
        rf"{re.escape(database.name)}{re.escape(DAMAGED_SUFFIX)}(\d{{8}}-\d{{6}})(?:{'|'.join(COMPANIONS)})?"
    )


def _user_version(connection: sqlite3.Connection) -> int:
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _failed_with(error: Exception, codes: set[int]) -> bool:
    """Return whether SQLite reported one of these primary result codes; Python's own errors carry none."""
    code = getattr(error, "sqlite_errorcode", 0)
    if code == sqlite3.SQLITE_IOERR_SHORT_READ or isinstance(error, MemoryError):
        # The file ends within a page, or the damaged length of a row is too much for SQLite.
        code = sqlite3.SQLITE_CORRUPT
    return code & 0xFF in codes


@contextmanager
def _trying(path: str) -> Iterator[None]:
    """Raise `UnavailableError` for what may work on the next try."""
    try:
        yield
    except (sqlite3.OperationalError, OSError) as error:
        if isinstance(error, OSError) or _failed_with(error, UNAVAILABLE):
            raise UnavailableError(f"{path} cannot be used: {error}") from error
        raise


def _check(path: str) -> str | None:
    """Return what SQLite finds wrong in a database, None where nothing is or a newer version wrote it.

    On a connection of its own: one that ran the check can refuse the checkpoint before a backup as locked. Not
    `quick_check`, which misses an index that does not match its table, where writes then fail.
    """
    try:
        with closing(sqlite3.connect(path)) as connection:
            connection.text_factory = lambda text: text.decode(errors="replace")
            if _user_version(connection) > SCHEMA_VERSION:
                return None
            try:
                result = connection.execute("PRAGMA integrity_check(1)").fetchone()[0]
            except sqlite3.OperationalError as error:
                if not _failed_with(error, {sqlite3.SQLITE_ERROR}):
                    raise
                # So fail `TAG_INDEX` on a row whose JSON is damaged and a damaged version of the search index. A file
                # format this SQLite does not know fails here too, and is no damage.
                connection.execute("SELECT count(*) FROM notifications NOT INDEXED").fetchone()
                result = str(error)
            if result == "ok" and _user_version(connection):
                result = _check_texts(connection)
    except UnicodeDecodeError as error:
        # SQLite's message quotes a damaged name of the schema, which Python cannot decode.
        return str(error)
    except sqlite3.DatabaseError as error:
        if _failed_with(error, DAMAGED):
            return str(error)
        raise
    return None if result == "ok" else str(result)


def _check_texts(connection: sqlite3.Connection) -> str:
    """Return "ok" where the texts of all notifications can be read, which SQLite does not check.

    Not what they say: a value this version does not know may come from a newer one.
    """
    connection.text_factory = str
    # Most recipients and origins repeat.
    parse = lru_cache(1000)(json.loads)
    try:
        for row in connection.execute("SELECT * FROM notifications NOT INDEXED"):
            if bytes in map(type, row):
                return "a text of a notification is a BLOB"
            for column in JSON_COLUMNS:
                if column < len(row) and row[column] is not None:
                    parse(row[column])
    except (sqlite3.OperationalError, TypeError, ValueError) as error:
        # Python's own error for a text it cannot decode has no code of SQLite.
        if hasattr(error, "sqlite_errorcode"):
            raise
        # Not the error itself, which may quote the notification.
        return f"a text of a notification cannot be read: {type(error).__name__}"
    return "ok"


def _read_through(path: str) -> None:
    """Read a database and its WAL to the end; raise where the disk does not give them."""
    for file in (Path(path), Path(f"{path}-wal")):
        with suppress(FileNotFoundError), file.open("rb") as content:
            while content.read(1 << 20):
                pass


def _damage(path: str) -> str | None:
    """Return what is damaged in a database, None where nothing is.

    The check reports a page the disk did not give like a damaged one, so it counts only once the whole file could be
    read.
    """
    if _check(path) is None:
        return None
    _read_through(path)
    return _check(path)


class SetAside(NamedTuple):
    """What became of a damaged database."""

    file: Path
    """Where the damaged file went."""
    rebuilt: bool
    """Whether its tables are in a new database in its place, or opening has to create an empty one."""


def _decoded(value: Any) -> Any:
    """Return a stored value, its text decoded, also one stored as a BLOB, as a title given as bytes once was."""
    return value.decode() if isinstance(value, bytes) else value


def _rebuild(path: str, rebuilt: Path) -> bool:
    """Copy the tables of a damaged database into a new one and build every index and the search index from them, as
    SQLite can neither drop nor rebuild an index with a damaged page; return whether any notification could be read,
    or there was none.

    What is damaged in the tables is left out. Works with every schema version, so a migration can follow. Not
    with `ATTACH`: a connection that read a damaged page may refuse to write, also to another database.
    """
    done = False
    try:
        with closing(sqlite3.connect(path)) as damaged, closing(sqlite3.connect(rebuilt)) as new:
            # Without it, SQLite refuses a file cut short as a whole.
            damaged.execute("PRAGMA writable_schema = ON")
            version = _user_version(damaged)
            objects = _schema_of(damaged, version)
            tables = [table for kind, table, _ in objects if kind == "table"]
            # Decoded value by value, as sqlite3 ends the whole query at a damaged text.
            damaged.text_factory = bytes
            # A journal file would be left by a crash.
            new.execute("PRAGMA journal_mode = MEMORY")
            new.execute("BEGIN")
            for kind, _, sql in objects:
                if kind == "table":
                    new.execute(sql)
            if _copy_tables(damaged, new, tables):
                for kind, _, sql in objects:
                    if kind != "table":
                        new.execute(sql)
                new.execute(f"PRAGMA user_version = {version}")
                new.commit()
                done = True
    except (sqlite3.Error, MemoryError, UnicodeDecodeError) as error:
        if _failed_with(error, UNAVAILABLE):
            raise
        # Not the error itself, which may quote a notification.
        _LOGGER.debug("The notifications of %s cannot be read either (%s)", path, type(error).__name__)
    finally:
        if not done:
            rebuilt.unlink(missing_ok=True)
    return done


def _schema_of(damaged: sqlite3.Connection, version: int) -> list[tuple[str, str, str]]:
    """Return the type, table and statement of each object of the journal in this schema version: of the current one
    from `SCHEMA`, as the damaged database may hold damaged names."""
    query = """SELECT type, tbl_name, sql FROM sqlite_master
               WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*' AND name NOT GLOB 'notifications_fts_*'"""
    with closing(sqlite3.connect(":memory:")) as new:
        new.executescript(SCHEMA)
        objects = new.execute(query).fetchall()
    if version == SCHEMA_VERSION:
        return objects
    tables = {table for _, table, _ in objects}
    return [row for row in damaged.execute(query) if row[1] in tables]


def _copy_tables(damaged: sqlite3.Connection, new: sqlite3.Connection, tables: Collection[str]) -> bool:
    """Copy what can be read of all tables; return whether any notification could be, or there was none."""
    known = _indexed(damaged)
    copied = _copy_rows(new, "notifications", _notifications(damaged, known))
    if copied < len(known):
        _LOGGER.warning("Could read %s of %s notifications", copied, len(known))
    if known and not copied:
        return False
    for table in tables:
        # Copying the notifications fills these.
        if table not in ("notifications", "notification_users", "notifications_fts"):
            try:
                # Not through the indexes, which may be damaged.
                _copy_rows(new, table, damaged.execute(f"SELECT * FROM {table} NOT INDEXED ORDER BY 1"))
            except READ_ERRORS as error:
                # Also where a damaged schema lost the table or a column.
                if _failed_with(error, UNAVAILABLE):
                    raise
                _LOGGER.warning("Could not read all of the table %s", table)
    if "notification_archive" in tables:
        # A new notification may get the rowid of one left out, and would be archived for its users.
        new.execute("DELETE FROM notification_archive WHERE notification NOT IN (SELECT rowid FROM notifications)")
    return True


def _indexed(damaged: sqlite3.Connection) -> set[int]:
    """Return the rowids of the notifications by what the indexes hold: a page lost from the table may leave no other
    trace."""
    rowids: set[int] = set()
    for query in (
        "SELECT _rowid_ FROM notifications INDEXED BY notifications_time ORDER BY time",
        "SELECT _rowid_ FROM notifications INDEXED BY notifications_time ORDER BY time DESC",
        "SELECT id FROM notifications_fts_docsize ORDER BY id",
        "SELECT id FROM notifications_fts_docsize ORDER BY id DESC",
    ):
        try:
            rowids.update(rowid for (rowid,) in damaged.execute(query))
        except READ_ERRORS as error:
            # An index may be damaged, or missing in an old version.
            if _failed_with(error, UNAVAILABLE):
                raise
    return rowids


def _notifications(damaged: sqlite3.Connection, known: set[int]) -> Iterator[tuple[Any, ...]]:
    """Read the notifications, those behind a damaged page one by one by the rowids around the known ones and those a
    scan from the end finds; add the rowids found to the known ones. Raise where there is nothing to read them by."""
    # Not through the indexes, which may be damaged. By `_rowid_`, as a damaged schema can make `rowid` a column
    # without a value.
    select = "SELECT _rowid_, * FROM notifications NOT INDEXED"
    found: set[int] = set()
    try:
        for rowid, _, *values in damaged.execute(f"{select} ORDER BY _rowid_"):
            found.add(rowid)
            yield rowid, *values
    except READ_ERRORS as error:
        if not _failed_with(error, DAMAGED):
            raise
        # The indexes may be damaged too, and not know how many are missing.
        _LOGGER.warning("Could not read all of the table notifications")
        # Only the rowids: rows inserted in falling order take nearly twice the space.
        backwards = "SELECT _rowid_ FROM notifications NOT INDEXED ORDER BY _rowid_ DESC"
        known.update(rowid for (rowid,) in _until_damage(damaged, backwards))
        # Those found too: a misplaced page may have had other rows with their rowids.
        for rowid in _rowids_around(known | found):
            for _, _, *values in _until_damage(damaged, f"{select} WHERE _rowid_ = ?", rowid):
                found.add(rowid)
                yield rowid, *values
        if not (known or found):
            raise
    known |= found


def _rowids_around(rowids: set[int]) -> Iterator[int]:
    """Yield these rowids with those between them and next to them, which a damaged index may no longer have."""
    done, end = -(2**63), 2**63
    for rowid, following in pairwise([*sorted(rowids), end]):
        first = max(done, rowid - ROWID_EDGE)
        done = following if following - rowid <= ROWID_GAP else rowid + ROWID_EDGE
        yield from range(first, done)


def _until_damage(damaged: sqlite3.Connection, query: str, *values: Any) -> Iterator[tuple[Any, ...]]:
    try:
        yield from damaged.execute(query, values)
    except READ_ERRORS as error:
        if not _failed_with(error, DAMAGED):
            raise


def _copy_rows(new: sqlite3.Connection, table: str, rows: Iterable[tuple[Any, ...]]) -> int:
    """Copy rows of a table, a notification with its users and into the search index; leave out those the panel could
    not read, and return how many were copied."""
    copied = left_out = 0
    for row in rows:
        added = 0
        try:
            values = [_decoded(value) for value in row]
            # A damaged unique index may have let a row in twice.
            insert = f"INSERT OR IGNORE INTO {table} VALUES ({_marks(values)})"
            added = new.execute(insert, values).rowcount
            if added and table == "notifications":
                values += ADDED_COLUMNS[len(row) - FIRST_COLUMNS :]
                if values[STATUS_COLUMN] == "partial":
                    # Until version 9.
                    values[STATUS_COLUMN] = Status.MIXED
                NotificationStore._index(new, row[0], NotificationStore._from_row(tuple(values)))
            copied += added
        except UNREADABLE:
            left_out += 1
            if added:
                # Only what this row added, and all of it: a damaged page may repeat the rowid of a sound one.
                new.execute("DELETE FROM notifications WHERE rowid = ?", (row[0],))
                new.execute("DELETE FROM notification_users WHERE notification = ?", (row[0],))
    if left_out:
        _LOGGER.warning("Left out %s damaged rows of the table %s", left_out, table)
    return copied


_setting_aside = threading.Lock()
"""Held while a damaged database is replaced: a cancelled setup leaves its thread at it when the next one starts."""


def set_aside_damaged(path: str) -> SetAside | None:
    """Rename a damaged database and put one rebuilt from its tables in its place, or none where they are damaged too,
    so opening creates a new one; return None where nothing is damaged."""
    database, rebuilt = Path(path), Path(f"{path}{REBUILT_SUFFIX}")
    with _setting_aside, _trying(path):
        # A crash or an error may have come after the damaged one was renamed.
        if not database.exists() and rebuilt.exists() and rebuilt.stat().st_size and _damage(str(rebuilt)) is None:
            times = [match[1] for match, _ in _files_named(database, _damaged_file)]
            damaged = Path(f"{path}{DAMAGED_SUFFIX}{max(times)}") if times else None
            _put_in_place(database, rebuilt, damaged)
            return SetAside(damaged, True) if damaged else None
        rebuilt.unlink(missing_ok=True)
        if (damage := _damage(path)) is None:
            return None
        if shutil.disk_usage(database.parent).free < (size := database.stat().st_size):
            raise OSError(errno.ENOSPC, f"it is damaged, and rebuilding it needs {size >> 20} MB of free space")
        complete = _rebuild(path, rebuilt)
        target = Path(f"{path}{DAMAGED_SUFFIX}{dt_util.now().strftime(DAMAGED_TIME)}")
        database.rename(target)
        _LOGGER.warning("%s is damaged (%s); moved it to %s", path, damage, target)
        if complete:
            _put_in_place(database, rebuilt, target)
        else:
            # One that cannot be moved does no harm here: SQLite drops a WAL without its database.
            with suppress(OSError):
                _move_companions(database, target)
        return SetAside(target, complete)


def _put_in_place(database: Path, rebuilt: Path, damaged: Path | None) -> None:
    """Put a rebuilt database in the place of the damaged one, whose WAL has to go first: SQLite would apply it."""
    _move_companions(database, damaged)
    rebuilt.rename(database)
    _LOGGER.warning("Rebuilt %s from the tables of the damaged one", database)


def _move_companions(database: Path, target: Path | None) -> None:
    """Move the WAL and SHM files of a renamed database after it, under the names SQLite looks for, or remove them
    where it is gone."""
    for suffix in COMPANIONS:
        file = Path(f"{database}{suffix}")
        if target is None:
            file.unlink(missing_ok=True)
        else:
            with suppress(FileNotFoundError):
                file.rename(f"{target}{suffix}")


def _files_named(database: Path, name: Callable[[Path], re.Pattern[str]]) -> list[tuple[re.Match[str], Path]]:
    """Return the files beside a database whose name matches what `name` makes of it, with the match."""
    pattern = name(database)
    try:
        return [(match, file) for file in database.parent.iterdir() if (match := pattern.fullmatch(file.name))]
    except OSError as error:
        _LOGGER.warning("Could not look for old copies of %s: %s", database, error)
        return []


def _remove_files(files: list[Path], before: float | None = None) -> None:
    """Remove files, with `before` only those last changed until then; one that cannot be removed is skipped."""
    for file in files:
        try:
            if before is not None and file.stat().st_mtime > before:
                continue
            file.unlink()
        except OSError as error:
            _LOGGER.warning("Could not remove %s: %s", file, error)
            continue
        _LOGGER.debug("Removed %s", file)


def _own_files(database: Path) -> list[Path]:
    """Return the files of a journal: its database, WAL and SHM files, the copies made before migrations and what was
    set aside."""
    own = {database.name, f"{database.name}{REBUILT_SUFFIX}", *(f"{database.name}{suffix}" for suffix in COMPANIONS)}
    kept = (_migration_copy(database), _damaged_file(database))
    return [
        file
        for file in database.parent.iterdir()
        if file.name in own or any(name.fullmatch(file.name) for name in kept)
    ]


def database_files(path: str) -> dict[str, int]:
    """Return the size of the database in bytes, and of the files that belong to it."""
    sizes = {}
    for file in sorted(_own_files(Path(path))):
        with suppress(OSError):
            sizes[file.name] = file.stat().st_size
    return sizes


def remove_database(path: str) -> None:
    """Delete a journal with every file that belongs to it.

    A database of a newer version, which setup refused, stays: it belongs to the version that wrote it.
    """
    # A cancelled setup may still be rebuilding.
    with _setting_aside:
        _remove_database(Path(path))


def _remove_database(database: Path) -> None:
    if database.exists():
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        try:
            newer = _user_version(connection) > SCHEMA_VERSION
        except sqlite3.DatabaseError as error:
            if not _failed_with(error, DAMAGED):
                raise
            newer = False
        finally:
            connection.close()
        if newer:
            _LOGGER.warning("Kept %s: a newer version of Notification Journal wrote it", database)
            return
    for file in _own_files(database):
        file.unlink(missing_ok=True)


class StatusFilter(StrEnum):
    """What the list can be limited to by status."""

    FAILED = "failed"
    """Failed in whole or in part."""
    UNCONFIRMED = "unconfirmed"
    """A push the push server did not confirm in time, and nothing failed."""
    ANSWERED = "answered"
    """Someone tapped a button; for a user limited to their own notifications, that user."""


@dataclass(frozen=True, slots=True)
class TagClose:
    """A call with a tag that ends the earlier notifications with that tag on the Companion app's phones it reaches.

    A newer notification replaces them, `clear_notification` withdraws them, on each of those phones that still shows
    them: where they are sent or unconfirmed. Only records sent up to `time` change (the recorder import replays older
    calls while recording runs). Submitted after the newer record, which links to each record it ended.
    """

    source: str
    tag: str
    devices: frozenset[str]
    """The Companion app's channels the call reaches."""
    status: Status
    time: datetime
    by: Origin
    record_id: str | None = None
    """The newer record, None for a call not recorded, such as `clear_notification` to phones only."""


class NewerSchemaError(RuntimeError):
    """The database was written by a newer version of the integration."""


class UnavailableError(RuntimeError):
    """The database cannot be used right now, as while another program locks it; its content may be fine."""


@dataclass(slots=True, kw_only=True)
class Query:
    """What to list: filters, order and page."""

    user_id: str | None = None
    text: str | None = None
    channel: str | None = None
    origin: str | None = None
    """The key of an origin (`origin_key`): an automation or script, `integration.<domain>`, or a kind."""
    status: StatusFilter | None = None
    tag: str | None = None
    """The Companion app's tag (`data.tag`) the notifications were sent with."""
    since: datetime | None = None
    until: datetime | None = None
    newest_first: bool = True
    group_by_origin: bool = False
    archive_user_id: str | None = None
    archived: bool = False
    limit: int = 50
    offset: int = 0
    with_counts: bool = True
    """Count the matches (and per origin); a further page of the same list needs no counts."""
    days_in: tzinfo | None = None
    """With the counts, also count the matches per day in this time zone."""


@dataclass(slots=True)
class CountedRows:
    """The counts of one view by quarter hour and origin, with what the statistics need around them."""

    rows: list[tuple[int, str, int, int, int, int]]
    previous: dict[str, tuple[int, int]]
    """The notifications and the failed ones of each origin in the span compared with."""
    oldest: int | None
    """The oldest quarter hour counted for the view."""
    counting_since: int | None
    """The oldest quarter hour counted at all: how far back a comparison can reach."""
    kept_since: float | None
    """When the oldest notification still kept was sent."""
    names: dict[str, str | None]
    """The name stored with the newest notification of each origin in rows that the user sees, where one is kept."""


@dataclass(frozen=True, slots=True)
class Link:
    """A notification another one links to, as the panel names it."""

    id: str
    title: str | None
    message: str
    time: datetime

    def as_dict(self) -> dict[str, Any]:
        """Return the link as plain data."""
        return {"id": self.id, "title": self.title, "message": self.message, "time": self.time.isoformat()}


class _Failure(NamedTuple):
    """An error of a call, as `mark_failed` takes it; `parent` the group that made the failed call, when known."""

    channel: str | None
    error: str
    unconfirmed: bool
    each: bool = False
    parent: str | None = None


@dataclass(slots=True)
class Links:
    """The notifications one replaced or withdrew with its tag, and those that replaced or withdrew it."""

    replaces: list[Link] = field(default_factory=list)
    replaced_by: list[Link] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Return the links as plain data."""
        return {
            "replaces": [link.as_dict() for link in self.replaces],
            "replaced_by": [link.as_dict() for link in self.replaced_by],
        }


@dataclass(slots=True)
class Page:
    """One page of records and the number of all that match."""

    records: list[NotificationRecord]
    total: int | None
    groups: dict[str, int] | None = None
    days: list[tuple[date, int]] | None = None
    """The days that hold matches and how many each, in the order of the list."""
    links: dict[str, Links] = field(default_factory=dict)
    """For each record, the notifications it replaced or withdrew with its tag and those that did so to it."""


def _where(query: Query) -> tuple[str, list[Any]]:
    """Return the WHERE clause of a query's filters and its parameters."""
    where: list[str] = []
    params: list[Any] = []
    if query.user_id is not None:
        where.append(VISIBLE_TO_USER)
        params.append(query.user_id)
    if query.archive_user_id is not None:
        where.append(archived_by(query.archived))
        params.append(query.archive_user_id)
    if query.text and (match := _fts_query(query.text)):
        where.append("rowid IN (SELECT rowid FROM notifications_fts WHERE notifications_fts MATCH ?)")
        params.append(match)
    if query.channel:
        where.append("(channel = ? OR grp = ?)")
        params.extend([query.channel, query.channel])
    if query.origin:
        where.append("origin_key = ?")
        params.append(query.origin)
    if query.status is StatusFilter.FAILED:
        where.append(FAILED_ROW)
    elif query.status is StatusFilter.UNCONFIRMED:
        where.append(UNCONFIRMED_ROW)
    elif query.status is StatusFilter.ANSWERED and query.user_id is not None:
        where.append("EXISTS (SELECT 1 FROM json_each(answers) WHERE json_extract(value, '$.user_id') = ?)")
        params.append(query.user_id)
    elif query.status is StatusFilter.ANSWERED:
        where.append("json_array_length(answers) > 0")
    if query.tag:
        where.append(f"{TAG_OF_ROW} = ?")
        params.append(query.tag)
    if query.since is not None:
        where.append("time >= ?")
        params.append(query.since.timestamp())
    if query.until is not None:
        where.append("time < ?")
        params.append(query.until.timestamp())
    return (f"WHERE {' AND '.join(where)}" if where else ""), params


LINK_COLUMNS = "id, title, message, time"


def _link(row: tuple[Any, ...]) -> Link:
    """A link from the first columns of a row, LINK_COLUMNS."""
    return Link(row[0], row[1], row[2], dt_util.utc_from_timestamp(row[3]))


def _marks(values: Collection[Any]) -> str:
    """The placeholders of an SQL list with these values."""
    return ", ".join("?" * len(values))


def _calls_json(calls: list[Call]) -> str:
    return json.dumps([call.as_dict() for call in calls])


TIME_TOLERANCE = 1e-3
END_WINDOW = max(PUSH_WINDOW, GROUP_LOG_WINDOW)
"""Seconds a failure can still be reported after its call: a push, or a group logging a member."""
"""Seconds a time read back from the database may be off: a timestamp keeps it to about the microsecond."""


def _same_time(stored: datetime | None, time: datetime) -> bool:
    return stored is not None and abs(stored.timestamp() - time.timestamp()) < TIME_TOLERANCE


def _showing(state: Status) -> bool:
    """Whether a phone in this state still shows the notification, so a tag can end it there."""
    return state in (Status.SENT, Status.UNCONFIRMED)


def _with_calls(record: NotificationRecord, match: Callable[[Call], bool], **fields: Any) -> list[Call] | None:
    """The record's calls with `fields` set on each device call `match` selects; None where it selects none."""
    selected = [not call.group and match(call) for call in record.inner_calls]
    if not any(selected):
        return None
    return [replace(c, **fields) if hit else c for c, hit in zip(record.inner_calls, selected, strict=True)]


def _from_devices(record: NotificationRecord, calls: list[Call], close: TagClose) -> NotificationRecord:
    """The record with these calls and the status they share; when and by whom only once a tag ended it on each."""
    status = _status(record.error, record.unconfirmed, calls) or Status.SENT
    ended = status in (Status.REPLACED, Status.WITHDRAWN)
    time, by = (close.time, close.by) if ended else (None, None)
    return replace(record, inner_calls=calls, status=status, status_time=time, status_by=by)


def _ended_by(record: NotificationRecord, close: TagClose) -> NotificationRecord | None:
    """The record after a tag ended it on the phones of `close` that still show it; None where it changed nothing."""
    if members(record.inner_calls):
        ended = {"ended": close.status, "ended_time": close.time, "ended_by": close.by}
        calls = _with_calls(record, lambda c: c.channel in close.devices and _showing(c.state), **ended)
        return None if calls is None else _from_devices(record, calls, close)
    if record.channel in close.devices and _showing(record.status):
        return replace(record, status=close.status, status_time=close.time, status_by=close.by)
    return None


def _ended_there(call: Call, close: TagClose) -> bool:
    return call.ended is close.status and _same_time(call.ended_time, close.time)


def _reopened(record: NotificationRecord, close: TagClose, phone: str) -> NotificationRecord | None:
    """The record before `close` ended it on a phone, as the newer call failed there; None where it had not."""
    if members(record.inner_calls):
        cleared = {"ended": None, "ended_time": None, "ended_by": None}
        calls = _with_calls(record, lambda c: c.channel == phone and _ended_there(c, close), **cleared)
        return None if calls is None else _from_devices(record, calls, close)
    if record.channel == phone and _ended_at(record, close):
        status = _status(record.error, record.unconfirmed, []) or Status.SENT
        return replace(record, status=status, status_time=None, status_by=None)
    return None


def _ended_at(record: NotificationRecord, close: TagClose, *, shown: bool = False) -> bool:
    """Whether `close` still ends the record on a phone; `shown` only on one it did not fail for."""
    if members(record.inner_calls):
        return any(_ended_there(c, close) and not (shown and c.failed) for c in members(record.inner_calls))
    failed = bool(record.error) and not record.unconfirmed
    return not (shown and failed) and record.status is close.status and _same_time(record.status_time, close.time)


def _devices_in(state: Status, record: NotificationRecord) -> set[str]:
    return {channel for channel, own in record.device_states.items() if own is state}


def _newly(state: Status, before: NotificationRecord, after: NotificationRecord) -> bool:
    """Whether a device of the notification, or the notification where no device is, is in this state only now."""
    if devices := _devices_in(state, after):
        return bool(devices - _devices_in(state, before))
    return after.status is state and before.status is not state


def _group_status(calls: list[Call]) -> Status | None:
    """The status of a group from the states of its devices: the one they share, mixed when they differ; None while
    each was sent."""
    states = set(device_states(calls).values())
    if states <= {Status.SENT}:
        return None
    return states.pop() if len(states) == 1 else Status.MIXED


def _status(error: str | None, unconfirmed: bool, calls: list[Call]) -> Status | None:
    """The status of a notification from its own error and those of its members; None while it has none."""
    if error and not unconfirmed:
        return Status.FAILED
    return _group_status(calls) or (Status.UNCONFIRMED if error else None)


def _next_status(before: Status, error: str | None, unconfirmed: bool, calls: list[Call]) -> Status:
    """The status after a change to the errors; one where nothing failed only replaces sent, unconfirmed or mixed, as a
    later status says more."""
    status = _status(error, unconfirmed, calls)
    if status is None:
        # Each device was sent at last, as one reached again by a call that arrived later.
        return Status.SENT if before in (Status.UNCONFIRMED, Status.FAILED, Status.MIXED) else before
    if counts_as(status, calls) is not Status.FAILED and before not in (Status.SENT, Status.UNCONFIRMED, Status.MIXED):
        return before
    return status


def _fts_query(text: str) -> str | None:
    terms = ['"' + term.replace('"', '""') + '"*' for term in text.split() if any(ch.isalnum() for ch in term)]
    return " AND ".join(terms) or None


def _people(record: NotificationRecord) -> str:
    return " ".join(sorted({r.name for r in record.all_recipients}))


class _Reading(threading.local):
    """The read-only connection of the reader's thread, which `_db` hands out there."""

    connection: sqlite3.Connection | None = None


class NotificationStore:
    """Write and read notifications; every write runs in one worker thread, in order.

    Writes come from event listeners and are only submitted; their order is kept because a single
    thread executes them. During a backup the worker waits, so the file on disk stays consistent; reads meanwhile go
    through a read-only connection in a thread of their own and see the journal as the backup started.
    """

    def __init__(self, path: str) -> None:
        """Prepare the store; async_open opens the database."""
        self._path = path
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="notification_journal")
        self._connection: sqlite3.Connection | None = None
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="notification_journal_read")
        self._reading = _Reading()
        self._pending: set[Future[Any]] = set()
        self._resume = threading.Event()
        self._resume.set()
        self._checkpointed: Future[None] = Future()
        self._closing = False
        self._pausing = threading.Lock()
        """Held while a pause starts or ends itself, so a replaced one cannot end the pause that replaces it."""
        self._listeners: list[Callable[[str, str, Answer | None], None]] = []
        self._on_add: list[Callable[[NotificationRecord], None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ends: dict[tuple[str, str, str], list[TagClose]] = {}
        self._newest_end = 0.0
        """What the latest calls' tags did on each phone, by source, tag and phone, until their push there fails:
        a failure reported after a later call hands what it ended there to the first of them. Only the worker thread
        uses it; an end older than `END_WINDOW` before the newest no failure can look for."""

    async def async_open(self) -> bool:
        """Open the database and create the schema; return whether it was created, as on first setup or after damage."""
        self._loop = asyncio.get_running_loop()
        return await self._run(self._open)

    @asynccontextmanager
    async def async_batch(self) -> AsyncIterator[None]:
        """Report no change made inside one by one, and one reload when leaving; others are reported as usual."""
        token = _batched.set(True)
        try:
            yield
        finally:
            try:
                await self.async_flush()
            finally:
                _batched.reset(token)
                self._notify("reload", "")

    def async_add_listener(self, listener: Callable[[str, str, Answer | None], None]) -> Callable[[], None]:
        """Call listener(change, record_id, answer) once a record was added, changed or removed, with the answer where
        it was answered; return the remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def async_close(self) -> None:
        """Finish pending writes and close the database."""
        self._closing = True
        self._resume.set()
        await self.async_flush()
        try:
            await asyncio.get_running_loop().run_in_executor(self._reader, self._close_reading)
            await self._run(self._close)
        finally:
            # Both are idle by now, so waiting for their threads does not hold up the event loop; none outlives
            # the store.
            self._executor.shutdown()
            self._reader.shutdown()

    async def async_flush(self) -> None:
        """Wait until every submitted write is done."""
        while self._pending:
            await asyncio.wait([asyncio.wrap_future(f) for f in list(self._pending)])

    def add(self, record: NotificationRecord) -> None:
        """Submit a new record; tell those who asked for new records right after, also inside a batch."""
        self._submit(self._insert, record, change="added")
        for listener in self._on_add:
            listener(record)

    def on_add(self, listener: Callable[[NotificationRecord], None]) -> Callable[[], None]:
        """Call listener(record) for every record submitted from now on; return the remover."""
        self._on_add.append(listener)
        return lambda: self._on_add.remove(listener)

    async def async_set_archived(
        self, record_ids: list[str], user_id: str, *, archived: bool, visible_to: str | None
    ) -> list[str]:
        """Archive records for one user, or restore them; only records visible_to that user count, if given. Return the
        IDs of those that changed."""
        return await self._run(self._set_archived, record_ids, user_id, archived, visible_to)

    async def async_delete(self, record_id: str) -> bool:
        """Delete a record; return whether it existed."""
        deleted = await self._run(self._delete, record_id)
        if deleted:
            self._notify("removed", record_id)
        return deleted

    def add_inner_call(self, record_id: str, call: Call) -> None:
        """Submit a call a group made for one of its members."""
        self._submit(self._append_call, record_id, call)

    def mark_failed(
        self, record_id: str, channel: str | None, error: str, *, unconfirmed: bool = False, each: bool = False
    ) -> None:
        """Submit an error of a call: on the member of a group with that channel, else on the record; a channel of None
        fails the record unless a device of it already failed, whose error it then is. With `each`, an error raised
        for a call to notify entities, it is also each of the devices of its group's.

        An unconfirmed error, a push the push server did not confirm in time, makes the device unconfirmed. A change is
        reported as a failure when a device newly failed and the notification counts as failed, else as an update.
        """
        self._submit(self._mark_failed, record_id, _Failure(channel, error, unconfirmed, each))

    def fail_member(self, record_id: str, call: Call) -> None:
        """Submit the error of a member a group could not reach: on its call, or as a call of its own when it made
        none, as when Home Assistant rejected it or does not know its action."""
        self._submit(self._fail_member, record_id, call)

    def set_status(self, record_id: str, status: Status, time: datetime, by: Origin | None) -> None:
        """Submit a change of status, with when and by whom it happened."""
        self._submit(self._update_status, record_id, status, time, by)

    def close_tagged(self, close: TagClose) -> None:
        """Submit the end of the earlier records with a tag."""
        self._submit(self._close_tagged, close)

    def reopen_tagged(self, close: TagClose, phone: str) -> None:
        """Submit that the call of `close` failed on a phone: the records it ended there show again, and it no longer
        links to one it ended nowhere else. Where a later notification with the tag reached that phone since, they
        are ended by it instead, which links to them, as the phone shows that one."""
        self._submit(self._reopen_tagged, close, phone)

    async def async_add_answer(
        self, source: str, answer: Answer, *, tag: str | None = None, message: str | None = None
    ) -> str | None:
        """Attach an answer to the record of a source sent before it that offered its button; return its id.

        `tag` and `message` are those of the notification it came from, None where unknown; the tag is empty where it
        had none. Several records may have offered the button, but none with both another tag and another message is
        taken. Of those left, one with that message comes first, then one with that tag, then one without a tag, then
        one that reached the user who answered, then the latest. The message comes before the tag, as notify groups
        can give a phone another tag than the record has.
        """
        record_id = await self._run(self._add_answer, source, answer, tag, message)
        if record_id is not None:
            self._notify("answered", record_id, answer)
        return record_id

    async def async_open_records(self, source: str) -> dict[str, tuple[str, datetime]]:
        """Return the records of a source that are still open, as {source_ref: (record id, time)}."""
        return await self._read(self._open_records, source)

    async def async_origin_names(self, user_id: str | None) -> dict[str, str | None]:
        """Return the origins that sent notifications, by key, limited to a user's records if given.

        Each comes with the name stored with its newest of those notifications.
        """
        return await self._read(self._origin_names, user_id)

    async def async_statistics(
        self, user_id: str | None, current: tuple[float, float], compared: tuple[float, float]
    ) -> CountedRows:
        """Return the counts of a span by quarter hour and origin, and of the span compared with by origin.

        For administrators, or a user's view if user_id is given.
        """
        return await self._read(self._statistics, user_id, current, compared)

    async def async_counts_since(self, start: datetime) -> Counts:
        """Return the counts of every notification sent since a moment on a quarter hour, such as a local midnight."""
        return await self._read(self._counts_since, slot_of(start.timestamp()))

    async def async_forget_imported(self) -> None:
        """Delete what an import from the recorder added, with its counts, so it can run again from the start."""
        await self._run(self._forget_imported)

    async def async_get(self, record_id: str) -> NotificationRecord | None:
        """Return one record."""
        return await self._read(self._get, record_id)

    async def async_summary(self) -> dict[str, Any]:
        """Return what the journal holds in numbers, for the diagnostics, the notifications by source and status."""
        return await self._read(self._summary)

    async def async_query(self, query: Query) -> Page:
        """Return the records that match a query."""
        return await self._read(self._query, query)

    async def async_links(
        self, records: list[NotificationRecord], user_id: str | None, archive_user_id: str | None, archived: bool
    ) -> dict[str, Links]:
        """Return for each record that can have some the notifications it replaced or withdrew and those that did so to
        it, newest first; for a user limited to their own notifications only those they see, and only those in the
        view of `archive_user_id` the records are in: the archive (`archived`) or the active ones."""
        return await self._read(self._links, records, user_id, archive_user_id, archived)

    async def async_purge(self, retention_days: int, max_entries: int, statistics_years: int) -> int:
        """Delete records older than the retention and beyond the maximum number; return how many.

        A damaged database goes once it was set aside for as long as the retention: its records would be gone by then.
        The counts are kept for statistics_years calendar years, and never shorter than the records.
        """
        cutoff = (dt_util.utcnow() - timedelta(days=retention_days)).timestamp()
        counts_cutoff = min(cutoff, year_start(dt_util.now(), statistics_years).timestamp())
        # First, as purging fails where the journal is damaged again.
        await self._run(self._remove_damaged, dt_util.now() - timedelta(days=retention_days))
        removed = await self._run(self._purge, cutoff, max_entries, counts_cutoff)
        if removed:
            self._notify("reload", "")
        return removed

    async def async_pause_for_backup(self) -> None:
        """Write the WAL into the database file and hold every further write until resumed, at most
        `BACKUP_PAUSE_LIMIT`, in one job, so no write comes between them; reads go on through `_read`."""
        await self.async_flush()
        with self._pausing:
            if self._closing:
                return
            self._resume.clear()
            self._checkpointed = checkpointed = Future[None]()
        self._executor.submit(self._pause, checkpointed)
        await asyncio.wrap_future(checkpointed)

    def resume_after_backup(self) -> None:
        """Let the held writes run again."""
        self._resume.set()

    def _submit(self, function: Callable[..., list[str] | dict[str, str]], *args: Any, change: str = "updated") -> None:
        """Run a write in the worker; it returns the ids of the records it changed, reported as `change`, or each with
        its own change."""
        future = self._executor.submit(function, *args)
        self._pending.add(future)
        reported = None if _batched.get() else change
        future.add_done_callback(lambda done: self._done(done, reported))

    def _done(self, future: Future[list[str] | dict[str, str]], change: str | None) -> None:
        """Queue the change report before the write stops counting as pending, so it is queued once a flush returns."""
        if (error := future.exception()) is not None:
            _LOGGER.warning("Could not store a notification: %s", error)
        elif change is not None and self._loop is not None and self._listeners:
            result = future.result()
            for record_id, kind in (result if isinstance(result, dict) else dict.fromkeys(result, change)).items():
                self._loop.call_soon_threadsafe(self._notify, kind, record_id)
        self._pending.discard(future)

    def _notify(self, change: str, record_id: str, answer: Answer | None = None) -> None:
        if _batched.get():
            return
        for listener in list(self._listeners):
            listener(change, record_id, answer)

    async def _run[T](self, function: Callable[..., T], *args: Any) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._executor, function, *args)

    async def _read[T](self, function: Callable[..., T], *args: Any) -> T:
        """Run a read in the worker, after the writes before it; during a backup in the reader, without them, once the
        WAL is written into the database file, so no read holds up the checkpoint."""
        if self._resume.is_set():
            return await self._run(function, *args)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._reader, self._read_only, self._checkpointed, function, *args)

    def _read_only[T](self, checkpointed: Future[None], function: Callable[..., T], *args: Any) -> T:
        wait((checkpointed,))
        if self._reading.connection is None:
            self._reading.connection = sqlite3.connect(f"{Path(self._path).absolute().as_uri()}?mode=ro", uri=True)
        return function(*args)

    def _close_reading(self) -> None:
        if (connection := self._reading.connection) is not None:
            connection.close()
            self._reading.connection = None

    def _db(self) -> sqlite3.Connection:
        if (reading := self._reading.connection) is not None:
            return reading
        if self._connection is None:
            raise RuntimeError("The Notification Journal database is not open")
        return self._connection

    def _open(self) -> bool:
        connection = sqlite3.connect(self._path, check_same_thread=False)
        try:
            with _trying(self._path):
                created = self._create(connection)
            # Not tried again by itself: each try would copy the whole database first.
            self._migrate(connection)
            with _trying(self._path):
                connection.execute("PRAGMA journal_mode = WAL")
                # Safe with WAL and much faster, as Home Assistant's recorder sets it for SQLite.
                connection.execute("PRAGMA synchronous = NORMAL")
                connection.execute("PRAGMA foreign_keys = ON")
        except BaseException:
            connection.close()
            raise
        self._connection = connection
        self._remove_migration_copies()
        return created

    def _remove_damaged(self, before: datetime) -> None:
        """Remove the damaged databases set aside before a local time."""
        expired = before.strftime(DAMAGED_TIME)
        files = _files_named(Path(self._path), _damaged_file)
        _remove_files([file for match, file in files if match[1] < expired])

    def _remove_migration_copies(self) -> None:
        """Remove the copies made before migrations: all but the latest, and that one after MIGRATION_COPY_DAYS."""
        copies = sorted((int(match[1]), file) for match, file in _files_named(Path(self._path), _migration_copy))
        expired = time.time() - MIGRATION_COPY_DAYS * 86400
        _remove_files([file for _, file in copies[:-1]])
        _remove_files([file for _, file in copies[-1:]], before=expired)

    def _create(self, connection: sqlite3.Connection) -> bool:
        """Create the schema of a new database; return whether it was one. Raise where a newer version wrote it."""
        if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'notifications'").fetchone() is None:
            # The commit is the last step that can fail, so the next try finds no database half made, nor a finished
            # one whose import nobody started.
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(f"BEGIN;{SCHEMA};PRAGMA user_version = {SCHEMA_VERSION};COMMIT;")
            return True
        if (version := _user_version(connection)) > SCHEMA_VERSION:
            raise NewerSchemaError(
                f"{self._path} has schema version {version}, this version of the integration knows "
                f"{SCHEMA_VERSION}; it was left untouched"
            )
        return False

    def _migrate(self, connection: sqlite3.Connection) -> None:
        """Bring an older database to SCHEMA_VERSION step by step after a backup."""
        version = max(_user_version(connection), 1)
        if version == SCHEMA_VERSION:
            return
        backup = sqlite3.connect(f"{self._path}{COPY_SUFFIX}{version}")
        with backup:
            connection.backup(backup)
        backup.close()
        for step in range(version + 1, SCHEMA_VERSION + 1):
            connection.execute("BEGIN")
            try:
                for statement in MIGRATIONS[step]:
                    if callable(statement):
                        statement(connection)
                    else:
                        connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {step}")
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            _LOGGER.info("Migrated %s to schema version %s", self._path, step)
        connection.executescript(SCHEMA)

    def _close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def _pause(self, checkpointed: Future[None]) -> None:
        try:
            if not checkpointed.set_running_or_notify_cancel():
                return
            try:
                busy = self._checkpoint()
            except BaseException as error:
                self._end_pause(checkpointed)
                checkpointed.set_exception(error)
                return
            if busy:
                _LOGGER.debug("The WAL could not be written into the database file before the backup")
            checkpointed.set_result(None)
            if not self._resume.wait(BACKUP_PAUSE_LIMIT) and self._end_pause(checkpointed):
                _LOGGER.warning("Backup did not finish within %s seconds; recording continues", BACKUP_PAUSE_LIMIT)
        finally:
            self._end_pause(checkpointed)

    def _end_pause(self, checkpointed: Future[None]) -> bool:
        """Let held writes run and reads go to the worker again; return whether this pause was still the one to end."""
        with self._pausing:
            if checkpointed is not self._checkpointed:
                return False
            self._resume.set()
            return True

    def _checkpoint(self) -> bool:
        """Write the WAL into the database file; return whether a reader kept it from finishing."""
        return bool(self._db().execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])

    def _insert(self, record: NotificationRecord) -> list[str]:
        db = self._db()
        with db:
            cursor = db.execute(
                """INSERT INTO notifications (id, time, source, channel, title, message, data, recipients, origin,
                       origin_kind, origin_entity_id, context_id, status, error, grp, inner_calls, source_ref,
                       status_time, status_by, answers, origin_key, resent_from, unconfirmed, counts_as, replaces)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    record.id,
                    record.time.timestamp(),
                    record.source,
                    record.channel,
                    record.title,
                    record.message,
                    None if record.data is None else json.dumps(record.data),
                    json.dumps([asdict(r) for r in record.recipients]),
                    json.dumps(asdict(record.origin)),
                    record.origin.kind.value,
                    record.origin.entity_id,
                    record.context_id,
                    record.status.value,
                    record.error,
                    record.group,
                    _calls_json(record.inner_calls),
                    record.source_ref,
                    record.status_time.timestamp() if record.status_time else None,
                    json.dumps(asdict(record.status_by)) if record.status_by else None,
                    json.dumps([answer.as_dict() for answer in record.answers]),
                    origin_key(record.origin),
                    record.resent_from,
                    record.unconfirmed,
                    record.counts_as,
                    json.dumps(record.replaces),
                ),
            )
            self._index(db, cursor.lastrowid, record)
            self._recount(db, None, record)
        return [record.id]

    def _append_call(self, record_id: str, call: Call) -> list[str]:
        db = self._db()
        with db:
            row = db.execute("SELECT rowid FROM notifications WHERE id = ?", (record_id,)).fetchone()
            if row is None:
                return []
            before = self._get_by_rowid(db, row[0])
            if before is None:
                return []
            placeholder = next((c for c in before.inner_calls if c.channel == call.channel and not c.context_id), None)
            if placeholder is None:
                calls = [*before.inner_calls, call]
            else:
                # The call of a member a group logged first, which arrived late: it keeps the logged error.
                merged = replace(call, error=placeholder.error, unconfirmed=placeholder.unconfirmed)
                calls = [merged if c is placeholder else c for c in before.inner_calls]
            status = _next_status(before.status, before.error, before.unconfirmed, calls)
            record = replace(before, inner_calls=calls, status=status)
            db.execute(
                "UPDATE notifications SET inner_calls = ?, status = ?, counts_as = ? WHERE rowid = ?",
                (_calls_json(calls), record.status.value, record.counts_as, row[0]),
            )
            self._index(db, row[0], record)
            self._recount(db, before, record)
        return [record_id]

    def _mark_failed(self, record_id: str, failure: _Failure) -> dict[str, str]:
        channel, error, unconfirmed, each, parent = failure
        db = self._db()
        if (record := self._get(record_id)) is None:
            return {}
        calls, record_error, record_unconfirmed = record.inner_calls, record.error, record.unconfirmed
        devices = members(calls)
        if channel is not None and devices:
            # The call the failing group made, else the latest call to the device: a call logs its failure when made.
            mine = [c for c in devices if c.channel == channel and can_replace(c.error, c.unconfirmed, unconfirmed)]
            found = next((c for c in reversed(mine) if c.parent == parent), mine[-1] if mine else None)
            if found is None:
                return {}
            marked = [found]
        elif not can_replace(record_error, record_unconfirmed, unconfirmed) or any(
            c.failed and not (each and (c.error or "").startswith(ABSENT)) for c in devices
        ):
            # Once a device failed, an error raised for the whole call is that device's, raised once for all; but not
            # one notify.send_message left out, which raised nothing.
            return {}
        else:
            record_error, record_unconfirmed = error, unconfirmed
            marked = [c for c in devices if can_replace(c.error, c.unconfirmed, unconfirmed)] if each else []
        ids = {id(c) for c in marked}
        calls = [replace(c, error=error, unconfirmed=unconfirmed) if id(c) in ids else c for c in calls]
        after = replace(
            record,
            status=_next_status(record.status, record_error, record_unconfirmed, calls),
            error=record_error,
            inner_calls=calls,
            unconfirmed=record_unconfirmed,
        )
        with db:
            db.execute(
                "UPDATE notifications SET status = ?, error = ?, inner_calls = ?, unconfirmed = ?, counts_as = ? "
                "WHERE id = ?",
                (
                    after.status.value,
                    record_error,
                    _calls_json(calls),
                    after.unconfirmed,
                    after.counts_as,
                    record_id,
                ),
            )
            self._recount(db, record, after)
        if _newly(Status.FAILED, record, after):
            return {record_id: "failed"}
        return {record_id: "unconfirmed" if _newly(Status.UNCONFIRMED, record, after) else "updated"}

    def _fail_member(self, record_id: str, call: Call) -> dict[str, str]:
        if (record := self._get(record_id)) is None:
            return {}
        if all(c.channel != call.channel for c in record.inner_calls):
            self._append_call(record_id, replace(call, error=None, unconfirmed=False))
        failure = _Failure(call.channel, call.error or "", call.unconfirmed, parent=call.parent)
        return self._mark_failed(record_id, failure)

    def _update_status(self, record_id: str, status: Status, time: datetime, by: Origin | None) -> list[str]:
        db = self._db()
        if (before := self._get(record_id)) is None:
            return []
        with db:
            self._write_state(db, before, replace(before, status=status, status_time=time, status_by=by))
        return [record_id]

    def _tagged(self, close: TagClose, where: str, *params: Any) -> list[NotificationRecord]:
        """The records with the tag of `close` sent up to its time that `where` selects, the newer record left out."""
        rows = (
            self._db()
            .execute(
                f"SELECT * FROM notifications WHERE source = ? AND time <= ? AND id != ? AND {TAG_OF_ROW} = ? "
                f"AND {where}",
                (close.source, close.time.timestamp(), close.record_id or "", close.tag, *params),
            )
            .fetchall()
        )
        return list(map(self._from_row, rows))

    def _close_tagged(self, close: TagClose) -> list[str]:
        db = self._db()
        with db:
            self._note_end(close)
            showing = (Status.SENT, Status.UNCONFIRMED, Status.MIXED)
            return self._end_tagged(db, close, self._tagged(close, f"status IN ({_marks(showing)})", *showing))

    def _end_tagged(
        self, db: sqlite3.Connection, close: TagClose, records: list[NotificationRecord], drop: str | None = None
    ) -> list[str]:
        """End the records on the phones of `close` that still show them, and link them from its record, which no
        longer links to `drop`."""
        changed = []
        for before in records:
            if (after := _ended_by(before, close)) is not None:
                self._write_state(db, before, after)
                changed.append(before.id)
        if (changed or drop) and close.record_id is not None and (newer := self._get(close.record_id)) is not None:
            replaces = [*(r for r in newer.replaces if r != drop and r not in changed), *changed]
            if replaces != newer.replaces:
                self._write_replaces(db, newer.id, replaces)
                changed.append(newer.id)
        return changed

    def _reopen_tagged(self, close: TagClose, phone: str) -> list[str]:
        db = self._db()
        changed, unlinked, reopened = [], set(), []
        with db:
            key = (close.source, close.tag, phone)
            self._ends[key] = [end for end in self._ends.get(key, []) if end != close]
            # What the close ended on every phone carries its time or a later one's; a mixed one carries none.
            since = close.time.timestamp() - TIME_TOLERANCE
            where = "(status = ? OR (status = ? AND status_time >= ?))"
            for before in self._tagged(close, where, Status.MIXED, close.status, since):
                if (after := _reopened(before, close, phone)) is not None:
                    self._write_state(db, before, after)
                    changed.append(before.id)
                    reopened.append(after)
                    if not _ended_at(after, close):
                        unlinked.add(before.id)
            later = self._later_end(close, phone)
            wanted = unlinked or later is not None
            newer = self._get(close.record_id) if close.record_id is not None and wanted else None
            if newer is not None and unlinked & set(newer.replaces):
                self._write_replaces(db, newer.id, [r for r in newer.replaces if r not in unlinked])
                changed.append(newer.id)
            if later is not None:
                # The phone still showed what the close ended there when the later one came, which ended that instead;
                # the failed one it links to only where it ended it on a phone that showed it.
                drop = newer.id if newer is not None and not _ended_at(newer, later, shown=True) else None
                changed += self._end_tagged(db, later, reopened, drop)
        return list(dict.fromkeys(changed))

    def _note_end(self, close: TagClose) -> None:
        self._newest_end = max(self._newest_end, close.time.timestamp())
        oldest = self._newest_end - END_WINDOW
        self._ends = {
            key: kept for key, ends in self._ends.items() if (kept := [e for e in ends if e.time.timestamp() >= oldest])
        }
        if close.time.timestamp() >= oldest:
            for phone in close.devices:
                self._ends.setdefault((close.source, close.tag, phone), []).append(close)

    def _later_end(self, close: TagClose, phone: str) -> TagClose | None:
        """What the first later call with the tag of `close` did on a phone, of those that did not fail there; one made
        at the same time counts as later."""
        for end in sorted(self._ends.get((close.source, close.tag, phone), []), key=lambda end: end.time):
            if end != close and end.time >= close.time and not self._failed_on(end.record_id, phone):
                return replace(end, devices=frozenset({phone}))
        return None

    def _failed_on(self, record_id: str | None, phone: str) -> bool:
        """Whether the record failed on a phone, as when its call raised; a call that is no record did not."""
        if record_id is None or (record := self._get(record_id)) is None:
            return False
        states = record.device_states
        return (states.get(phone) if states else record.status) is Status.FAILED

    def _write_state(self, db: sqlite3.Connection, before: NotificationRecord, after: NotificationRecord) -> None:
        db.execute(
            "UPDATE notifications SET status = ?, status_time = ?, status_by = ?, inner_calls = ?, counts_as = ? "
            "WHERE id = ?",
            (
                after.status.value,
                after.status_time.timestamp() if after.status_time else None,
                json.dumps(asdict(after.status_by)) if after.status_by else None,
                _calls_json(after.inner_calls),
                after.counts_as,
                before.id,
            ),
        )
        self._recount(db, before, after)

    @staticmethod
    def _write_replaces(db: sqlite3.Connection, record_id: str, replaces: list[str]) -> None:
        db.execute("UPDATE notifications SET replaces = ? WHERE id = ?", (json.dumps(replaces), record_id))

    def _add_answer(self, source: str, answer: Answer, tag: str | None, message: str | None) -> str | None:
        db = self._db()

        def latest(where: str, params: list[Any]) -> tuple[int, str] | None:
            found: tuple[int, str] | None = db.execute(
                f"SELECT rowid, id FROM notifications WHERE {where} ORDER BY time DESC, rowid DESC LIMIT 1", params
            ).fetchone()
            return found

        where = (
            "source = ? AND time <= ? AND EXISTS "
            "(SELECT 1 FROM json_each(data, '$.data.actions') "
            "WHERE CASE type WHEN 'object' THEN json_extract(value, '$.action') END = ?)"
        )
        params: list[Any] = [source, answer.time.timestamp(), answer.action]
        if tag is not None:
            where += f" AND ({TAG_SENT_BACK} IN ('', ?) OR message = ?)"
            params += [tag, message]
        if (row := latest(where, params)) is None:
            return None
        for condition, value in (
            ("message = ?", message),
            (f"{TAG_SENT_BACK} = ?", tag),
            (f"{TAG_SENT_BACK} IN ('', ?)", tag),
            ("rowid IN (SELECT notification FROM notification_users WHERE user_id = ?)", answer.user_id),
        ):
            if value is None:
                continue
            narrowed = f"{where} AND {condition}"
            if (closer := latest(narrowed, [*params, value])) is not None:
                row, where, params = closer, narrowed, [*params, value]
        with db:
            before = self._get_by_rowid(db, row[0])
            db.execute(
                "UPDATE notifications SET answers = json_insert(answers, '$[#]', json(?)) WHERE rowid = ?",
                (json.dumps(answer.as_dict()), row[0]),
            )
            if before is not None:
                self._recount(db, before, replace(before, answers=[*before.answers, answer]))
        return row[1]

    def _open_records(self, source: str) -> dict[str, tuple[str, datetime]]:
        rows = self._db().execute(
            "SELECT source_ref, id, time FROM notifications WHERE source = ? AND source_ref IS NOT NULL AND status = ?",
            (source, Status.SENT.value),
        )
        return {ref: (record_id, dt_util.utc_from_timestamp(time)) for ref, record_id, time in rows}

    def _recount(self, db: sqlite3.Connection, before: NotificationRecord | None, after: NotificationRecord) -> None:
        """Move a notification's counts from what it was (None when new) to what it is."""
        self._apply(db, after, difference(counts_of(before), counts_of(after)))

    @staticmethod
    def _apply(db: sqlite3.Connection, record: NotificationRecord, changes: dict[str, Counts]) -> None:
        if changes:
            db.executemany(
                UPSERT_COUNTS,
                [
                    (view, slot_of(record.time.timestamp()), origin_key(record.origin), *counts)
                    for view, counts in changes.items()
                ],
            )

    @staticmethod
    def _index(db: sqlite3.Connection, rowid: int | None, record: NotificationRecord) -> None:
        db.executemany(
            "INSERT OR IGNORE INTO notification_users (notification, user_id) VALUES (?, ?)",
            [(rowid, user_id) for user_id in record.user_ids],
        )
        db.execute("DELETE FROM notifications_fts WHERE rowid = ?", (rowid,))
        db.execute(
            "INSERT INTO notifications_fts (rowid, title, message, channel, people, origin) VALUES (?, ?, ?, ?, ?, ?)",
            (
                rowid,
                record.title or "",
                record.spoken_text or record.message,
                record.channel,
                _people(record),
                record.origin.name or "",
            ),
        )

    def _set_archived(self, record_ids: list[str], user_id: str, archived: bool, visible_to: str | None) -> list[str]:
        db = self._db()
        marks = _marks(record_ids)
        scope = f" AND {VISIBLE_TO_USER}" if visible_to else ""
        rows = db.execute(
            f"SELECT rowid, id FROM notifications WHERE id IN ({marks}){scope}",
            [*record_ids, *([visible_to] if visible_to else [])],
        ).fetchall()
        now = dt_util.utcnow().timestamp()
        changed = []
        with db:
            for rowid, record_id in rows:
                if archived:
                    cursor = db.execute(
                        "INSERT OR IGNORE INTO notification_archive (notification, user_id, time) VALUES (?, ?, ?)",
                        (rowid, user_id, now),
                    )
                else:
                    cursor = db.execute(
                        "DELETE FROM notification_archive WHERE notification = ? AND user_id = ?", (rowid, user_id)
                    )
                if cursor.rowcount:
                    changed.append(record_id)
        return changed

    def _delete(self, record_id: str) -> bool:
        db = self._db()
        with db:
            return db.execute("DELETE FROM notifications WHERE id = ?", (record_id,)).rowcount > 0

    def _links(
        self, records: list[NotificationRecord], user_id: str | None, archive_user_id: str | None, archived: bool
    ) -> dict[str, Links]:
        """The links of the records that can have some, to the notifications `user_id` sees (all for None) in the
        view the records are in: those `archive_user_id` archived, or did not."""
        db = self._db()
        links = {record.id: Links() for record in records if record.may_link}
        if not links:
            return {}
        marks = _marks(links)
        scope, params = "", []
        if user_id is not None:
            # VISIBLE_TO_USER and archived_by start with the rowid, which the prefix ties to the table they are about.
            scope, params = f" AND n.{VISIBLE_TO_USER}", [user_id]
        if archive_user_id is not None:
            scope += " AND n." + archived_by(archived)
            params.append(archive_user_id)
        since = min(record.time for record in records if record.id in links).timestamp()
        columns = ", ".join(f"n.{column}" for column in LINK_COLUMNS.split(", "))
        replaces = db.execute(
            f"SELECT o.id, {columns} FROM notifications o, json_each(o.replaces) r "
            f"JOIN notifications n ON n.id = r.value WHERE o.id IN ({marks}){scope} ORDER BY n.time DESC",
            [*links, *params],
        )
        # What replaced one is newer than it, which the index on the time finds; its tag may differ by phone.
        replaced_by = db.execute(
            f"SELECT r.value, {columns} FROM notifications n, json_each(n.replaces) r "
            f"WHERE n.time >= ? AND n.replaces != '[]' AND r.value IN ({marks}){scope} ORDER BY n.time DESC",
            [since, *links, *params],
        )
        for rows, kind in ((replaces, "replaces"), (replaced_by, "replaced_by")):
            for record_id, *link in rows:
                getattr(links[record_id], kind).append(_link(link))
        return links

    def _get(self, record_id: str) -> NotificationRecord | None:
        row = self._db().execute("SELECT * FROM notifications WHERE id = ?", (record_id,)).fetchone()
        return None if row is None else self._from_row(row)

    def _get_by_rowid(self, db: sqlite3.Connection, rowid: int) -> NotificationRecord | None:
        row = db.execute("SELECT * FROM notifications WHERE rowid = ?", (rowid,)).fetchone()
        return None if row is None else self._from_row(row)

    def _query(self, query: Query) -> Page:
        clause, params = _where(query)
        order = "DESC" if query.newest_first else "ASC"
        db = self._db()
        total = days = None
        if query.with_counts and query.days_in is not None:
            days = self._days(clause, params, query.days_in, query.newest_first)
            total = sum(count for _, count in days)
        elif query.with_counts:
            total = db.execute(f"SELECT count(*) FROM notifications {clause}", params).fetchone()[0]
        groups = None
        sort = f"time {order}, rowid {order}"
        if query.group_by_origin:
            if query.with_counts:
                groups = dict(
                    db.execute(
                        f"SELECT origin_key, count(*) FROM notifications {clause} GROUP BY origin_key", params
                    ).fetchall()
                )
            sort = f"origin_entity_id IS NULL, origin_entity_id, origin_kind, origin_key, {sort}"
        rows = db.execute(
            f"SELECT * FROM notifications {clause} ORDER BY {sort} LIMIT ? OFFSET ?",
            [*params, query.limit, query.offset],
        ).fetchall()
        records = [self._from_row(row) for row in rows]
        links = self._links(records, query.user_id, query.archive_user_id, query.archived)
        return Page(records=records, total=total, groups=groups, days=days, links=links)

    def _days(self, clause: str, params: list[Any], zone: tzinfo, newest_first: bool) -> list[tuple[date, int]]:
        """Count the matches per local day; every time zone is a whole number of quarter hours from UTC, so the
        quarter hours counted in SQL each fall within one local day."""
        counted: Counter[date] = Counter()
        slots = self._db().execute(
            f"SELECT CAST(time / {SLOT} AS INTEGER), count(*) FROM notifications {clause} GROUP BY 1", params
        )
        for slot, count in slots:
            counted[datetime.fromtimestamp(slot * SLOT, zone).date()] += count
        return sorted(counted.items(), reverse=newest_first)

    def _forget_imported(self) -> None:
        db = self._db()
        with db:
            for row in db.execute("SELECT * FROM notifications WHERE json_extract(origin, '$.imported')").fetchall():
                record = self._from_row(row)
                self._apply(db, record, difference(counts_of(record), {}))
            db.execute("DELETE FROM notifications WHERE json_extract(origin, '$.imported')")

    def _stored_names(self, keys: str, params: list[Any], user_id: str | None) -> dict[str, str | None]:
        """Return the name stored with the newest notification of each origin key the query `keys` selects, of the
        notifications a user sees if given."""
        scope, scope_params = (f" AND {VISIBLE_TO_USER}", [user_id]) if user_id is not None else ("", [])
        rows = self._db().execute(
            f"""SELECT k.key, (SELECT json_extract(origin, '$.name') FROM notifications
                                WHERE origin_key = k.key{scope} ORDER BY time DESC, rowid DESC LIMIT 1)
                FROM ({keys}) k""",
            [*scope_params, *params],
        )
        return dict(rows.fetchall())

    def _origin_names(self, user_id: str | None) -> dict[str, str | None]:
        keys = "SELECT DISTINCT origin_key AS key FROM notifications"
        if user_id is not None:
            return self._stored_names(f"{keys} WHERE {VISIBLE_TO_USER}", [user_id], user_id)
        return self._stored_names(keys, [], None)

    def _statistics(
        self, user_id: str | None, current: tuple[float, float], compared: tuple[float, float]
    ) -> CountedRows:
        db = self._db()
        users = [ALL] if user_id is None else [user_id, EVERYONE]
        view = f"user_id IN ({_marks(users)})"
        within = f"FROM notification_counts WHERE {view} AND slot >= ? AND slot < ?"
        rows = db.execute(
            f"SELECT slot, origin, {', '.join(f'sum({column})' for column in COUNT_COLUMNS)} {within} "
            "GROUP BY slot, origin",
            [*users, *current],
        ).fetchall()
        previous = {
            origin: (notifications, failed)
            for origin, notifications, failed in db.execute(
                f"SELECT origin, sum(notifications), sum(failed) {within} GROUP BY origin", [*users, *compared]
            )
        }
        keys = sorted({row[1] for row in rows} | previous.keys())
        return CountedRows(
            rows=rows,
            previous=previous,
            oldest=db.execute(f"SELECT min(slot) FROM notification_counts WHERE {view}", users).fetchone()[0],
            counting_since=db.execute("SELECT min(slot) FROM notification_counts").fetchone()[0],
            kept_since=db.execute("SELECT min(time) FROM notifications").fetchone()[0],
            names=self._stored_names("SELECT value AS key FROM json_each(?)", [json.dumps(keys)], user_id),
        )

    def _summary(self) -> dict[str, Any]:
        db = self._db()
        counts = db.execute(
            "SELECT source, status, count(*) FROM notifications GROUP BY source, status ORDER BY source, status"
        )
        oldest, newest = db.execute("SELECT min(time), max(time) FROM notifications").fetchone()
        return {
            "schema_version": _user_version(db),
            "notifications": {(source, status): count for source, status, count in counts},
            "oldest": None if oldest is None else dt_util.utc_from_timestamp(oldest).isoformat(),
            "newest": None if newest is None else dt_util.utc_from_timestamp(newest).isoformat(),
            "archived": db.execute("SELECT count(DISTINCT notification) FROM notification_archive").fetchone()[0],
            "quarter_hours": db.execute("SELECT count(DISTINCT slot) FROM notification_counts").fetchone()[0],
        }

    def _counts_since(self, slot: int) -> Counts:
        row = (
            self._db()
            .execute(
                f"SELECT {', '.join(f'coalesce(sum({column}), 0)' for column in COUNT_COLUMNS)} "
                "FROM notification_counts WHERE user_id = ? AND slot >= ?",
                (ALL, slot),
            )
            .fetchone()
        )
        return tuple(row)

    def _purge(self, cutoff: float, max_entries: int, counts_cutoff: float) -> int:
        db = self._db()
        with db:
            db.execute("DELETE FROM notification_counts WHERE slot < ?", (counts_cutoff,))
            removed = db.execute("DELETE FROM notifications WHERE time < ?", (cutoff,)).rowcount
            removed += db.execute(
                """DELETE FROM notifications WHERE rowid IN (
                       SELECT rowid FROM notifications ORDER BY time DESC, rowid DESC LIMIT -1 OFFSET ?)""",
                (max_entries,),
            ).rowcount
        return removed

    @staticmethod
    def _from_row(row: tuple[Any, ...]) -> NotificationRecord:
        (
            _rowid,
            record_id,
            time,
            source,
            channel,
            title,
            message,
            data,
            recipients,
            origin,
            _origin_kind,
            _origin_entity_id,
            context_id,
            status,
            error,
            group,
            inner_calls,
            source_ref,
            status_time,
            status_by,
            answers,
            _origin_key,
            resent_from,
            unconfirmed,
            _counts_as,
            replaces,
        ) = row
        return NotificationRecord(
            id=record_id,
            time=dt_util.utc_from_timestamp(time),
            source=source,
            channel=channel,
            title=title,
            message=message,
            data=None if data is None else json.loads(data),
            recipients=[recipient_from_dict(r) for r in json.loads(recipients)],
            origin=origin_from_dict(json.loads(origin)),
            context_id=context_id,
            status=Status(status),
            error=error,
            group=group,
            inner_calls=[call_from_dict(c) for c in json.loads(inner_calls)],
            source_ref=source_ref,
            status_time=None if status_time is None else dt_util.utc_from_timestamp(status_time),
            status_by=None if status_by is None else origin_from_dict(json.loads(status_by)),
            answers=[answer_from_dict(a) for a in json.loads(answers)],
            resent_from=resent_from,
            unconfirmed=bool(unconfirmed),
            replaces=json.loads(replaces),
        )
