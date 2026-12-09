"""Keep the recorded notifications in an SQLite database of their own."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from collections.abc import AsyncIterator, Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from pathlib import Path
from typing import Any

from homeassistant.util import dt as dt_util

from .const import INTEGRATION_KEY_PREFIX
from .models import (
    EVERYONE,
    Answer,
    Call,
    NotificationRecord,
    Origin,
    Status,
    answer_from_dict,
    call_from_dict,
    can_replace,
    origin_from_dict,
    recipient_from_dict,
    timed_out,
)
from .origin import origin_key
from .statistics import (
    ALL,
    COUNT_COLUMNS,
    COUNTS_SCHEMA,
    FAILED,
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

SCHEMA_VERSION = 9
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
TAG_INDEX = (
    f"CREATE INDEX IF NOT EXISTS notifications_tag ON notifications ({TAG_OF_ROW}) WHERE {TAG_OF_ROW} IS NOT NULL"
)
FAILED_ROW = f"status IN ({', '.join(f"'{status}'" for status in FAILED)})"
FAILED_ROW_ANY_VERSION = f"status IN ({', '.join(f"'{status}'" for status in (*FAILED, 'partial'))})"
"""What counts as failed under the names of every version: the steps before version 9, which renamed `partial`, also
run on databases that still have it."""

_batched: ContextVar[bool] = ContextVar("notification_journal_batched", default=False)
"""Read where a change is submitted or reported: a write finishes in the worker thread, whose context never has it."""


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
    unconfirmed INTEGER NOT NULL DEFAULT 0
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


def _mark_unconfirmed(db: sqlite3.Connection) -> None:
    """Make the pushes the push server did not confirm in time, which were recorded as failed, unconfirmed; those no
    longer failed in whole or in part stop counting as failed."""
    uncounted = []
    rows = db.execute(
        f"SELECT rowid, time, origin_key, status, error, inner_calls, {USERS_OF_ROW} FROM notifications n "
        f"WHERE {FAILED_ROW_ANY_VERSION}"
    ).fetchall()
    for rowid, sent, key, before, error, inner_calls, users in rows:
        calls = [call_from_dict(c) for c in json.loads(inner_calls)]
        calls = [replace(c, unconfirmed=True) if not c.group and timed_out(c.error) else c for c in calls]
        unconfirmed = timed_out(error)
        status = _status(error, unconfirmed, calls)
        db.execute(
            "UPDATE notifications SET status = ?, unconfirmed = ?, inner_calls = ? WHERE rowid = ?",
            (status.value if status else before, unconfirmed, json.dumps([asdict(c) for c in calls]), rowid),
        )
        if status is not None and status not in FAILED:
            uncounted.extend((view, slot_of(sent), key) for view in views_of(_users_of(users)))
    db.executemany(
        "UPDATE notification_counts SET failed = failed - 1 "
        "WHERE user_id = ? AND slot = ? AND origin = ? AND failed > 0",
        uncounted,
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
}
"""The steps from the previous schema version to each version; a new version adds its step here."""


COPY_SUFFIX = ".bak-v"
"""The suffix of a copy made before a migration, followed by the version it was."""


def _migration_copy(database: Path) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(database.name)}{re.escape(COPY_SUFFIX)}(\d+)")


def _user_version(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def remove_database(path: str) -> None:
    """Delete a journal: its database, WAL and SHM files and the copies made before migrations.

    A database of a newer version, which setup refused, stays: it belongs to the version that wrote it.
    """
    database = Path(path)
    if database.exists():
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        try:
            newer = _user_version(connection) > SCHEMA_VERSION
        finally:
            connection.close()
        if newer:
            _LOGGER.warning("Kept %s: a newer version of Notification Journal wrote it", database)
            return
    copy = _migration_copy(database)
    for file in database.parent.iterdir():
        if file.name in (database.name, f"{database.name}-wal", f"{database.name}-shm") or copy.fullmatch(file.name):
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
    """A notification with a tag that ends the earlier ones with that tag on the Companion app's devices it reaches.

    A newer notification replaces them, `clear_notification` withdraws them; only records still sent and
    unanswered, sent up to `time` (the recorder import replays older calls while recording runs), whose devices
    among `companion` are all in `devices` change. Submitted before the newer record.
    """

    source: str
    tag: str
    devices: frozenset[str]
    """The Companion app's channels the call reaches."""
    companion: frozenset[str]
    """Every channel of the Companion app; a record's other channels do not count."""
    status: Status
    time: datetime
    by: Origin


class NewerSchemaError(RuntimeError):
    """The database was written by a newer version of the integration."""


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
    """The name stored with the newest notification of each origin in rows, where one is kept."""


@dataclass(slots=True)
class Page:
    """One page of records and the number of all that match."""

    records: list[NotificationRecord]
    total: int | None
    groups: dict[str, int] | None = None
    days: list[tuple[date, int]] | None = None
    """The days that hold matches and how many each, in the order of the list."""


def _where(query: Query) -> tuple[str, list[Any]]:
    """Return the WHERE clause of a query's filters and its parameters."""
    where: list[str] = []
    params: list[Any] = []
    if query.user_id is not None:
        where.append(VISIBLE_TO_USER)
        params.append(query.user_id)
    if query.archive_user_id is not None:
        archived = "IN" if query.archived else "NOT IN"
        where.append(f"rowid {archived} (SELECT notification FROM notification_archive WHERE user_id = ?)")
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
        where.append(f"status = '{Status.UNCONFIRMED}'")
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


def _group_status(calls: list[Call]) -> Status | None:
    """The status of a group from its members that are no groups themselves; None while none of them failed or went
    unconfirmed."""
    members = [call for call in calls if not call.group]
    failed = [call.failed for call in members]
    if any(failed):
        return Status.FAILED if all(failed) else Status.MIXED
    return Status.UNCONFIRMED if any(call.unconfirmed for call in members) else None


def _status(error: str | None, unconfirmed: bool, calls: list[Call]) -> Status | None:
    """The status of a notification from its own error and those of its members; None while it has none."""
    if error and not unconfirmed:
        return Status.FAILED
    return _group_status(calls) or (Status.UNCONFIRMED if error else None)


def _next_status(before: Status, error: str | None, unconfirmed: bool, calls: list[Call]) -> Status:
    """The status after a change to the errors; unconfirmed only replaces sent, as a later status says more."""
    status = _status(error, unconfirmed, calls)
    if status is None or (status is Status.UNCONFIRMED and before is not Status.SENT):
        return before
    return status


def _fts_query(text: str) -> str | None:
    terms = ['"' + term.replace('"', '""') + '"*' for term in text.split() if any(ch.isalnum() for ch in term)]
    return " AND ".join(terms) or None


def _people(record: NotificationRecord) -> str:
    return " ".join(sorted({r.name for r in record.all_recipients}))


class NotificationStore:
    """Write and read notifications; every database access runs in one worker thread, in order.

    Writes come from event listeners and are only submitted; their order is kept because a single
    thread executes them. During a backup the worker waits, so the file on disk stays consistent.
    """

    def __init__(self, path: str) -> None:
        """Prepare the store; async_open opens the database."""
        self._path = path
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="notification_journal")
        self._connection: sqlite3.Connection | None = None
        self._pending: set[Future[Any]] = set()
        self._resume = threading.Event()
        self._listeners: list[Callable[[str, str], None]] = []
        self._on_add: list[Callable[[NotificationRecord], None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    async def async_open(self) -> bool:
        """Open the database and create the schema; return whether it was created, as on first setup."""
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

    def async_add_listener(self, listener: Callable[[str, str], None]) -> Callable[[], None]:
        """Call listener(change, record_id) once a record was added, changed or removed; return the remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def async_close(self) -> None:
        """Finish pending writes and close the database."""
        self._resume.set()
        await self.async_flush()
        await self._run(self._close)
        self._executor.shutdown(wait=False)

    async def async_flush(self) -> None:
        """Wait until every submitted write is done."""
        while self._pending:
            await asyncio.wait([asyncio.wrap_future(f) for f in list(self._pending)])

    def add(self, record: NotificationRecord) -> None:
        """Submit a new record; tell those who asked for new records right away, also inside a batch."""
        for listener in self._on_add:
            listener(record)
        self._submit(self._insert, record, change="added")

    def on_add(self, listener: Callable[[NotificationRecord], None]) -> Callable[[], None]:
        """Call listener(record) for every record submitted from now on; return the remover."""
        self._on_add.append(listener)
        return lambda: self._on_add.remove(listener)

    async def async_set_archived(
        self, record_ids: list[str], user_id: str, *, archived: bool, visible_to: str | None
    ) -> int:
        """Archive records for one user, or restore them; only records visible_to that user count, if given."""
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

    def mark_failed(self, record_id: str, channel: str | None, error: str, *, unconfirmed: bool = False) -> None:
        """Submit an error of a call: on the member of a group with that channel, which then failed in part or whole,
        else on the record; a channel of None fails the record unless its members already show what failed.

        An unconfirmed error, a push the push server did not confirm in time, makes it unconfirmed where nothing failed,
        and is reported as an update rather than a failure.
        """
        change = "updated" if unconfirmed else "failed"
        self._submit(self._mark_failed, record_id, channel, error, unconfirmed, change=change)

    def set_status(self, record_id: str, status: Status, time: datetime, by: Origin | None) -> None:
        """Submit a change of status, with when and by whom it happened."""
        self._submit(self._update_status, record_id, status, time, by)

    def close_tagged(self, close: TagClose) -> None:
        """Submit the end of the earlier records with a tag."""
        self._submit(self._close_tagged, close)

    async def async_add_answer(self, source: str, answer: Answer) -> str | None:
        """Attach an answer to the latest record of a source sent before it that offered its button; return its id.

        A record that reached the user who answered comes first; an action ID used by several
        notifications belongs to the most recent one.
        """
        record_id = await self._run(self._add_answer, source, answer)
        if record_id is not None:
            self._notify("updated", record_id)
        return record_id

    async def async_open_records(self, source: str) -> dict[str, tuple[str, datetime]]:
        """Return the records of a source that are still open, as {source_ref: (record id, time)}."""
        return await self._run(self._open_records, source)

    async def async_facets(self, user_id: str | None) -> dict[str, list[dict[str, str | None]]]:
        """Return the origins that sent notifications, by key, limited to a user's records if given.

        Each comes with the name stored with its newest notification (SQLite takes the bare column from the row of max).
        """
        return await self._run(self._facets, user_id)

    async def async_statistics(
        self, user_id: str | None, current: tuple[float, float], compared: tuple[float, float]
    ) -> CountedRows:
        """Return the counts of a span by quarter hour and origin, and of the span compared with by origin.

        For administrators, or a user's view if user_id is given.
        """
        return await self._run(self._statistics, user_id, current, compared)

    async def async_counts_since(self, start: datetime) -> Counts:
        """Return the counts of every notification sent since a moment on a quarter hour, such as a local midnight."""
        return await self._run(self._counts_since, slot_of(start.timestamp()))

    async def async_forget_imported(self) -> None:
        """Delete what an import from the recorder added, with its counts, so it can run again from the start."""
        await self._run(self._forget_imported)

    async def async_get(self, record_id: str) -> NotificationRecord | None:
        """Return one record."""
        return await self._run(self._get, record_id)

    async def async_query(self, query: Query) -> Page:
        """Return the records that match a query."""
        return await self._run(self._query, query)

    async def async_purge(self, retention_days: int, max_entries: int, statistics_years: int) -> int:
        """Delete records older than the retention and beyond the maximum number; return how many.

        The counts are kept for statistics_years calendar years, and never shorter than the records.
        """
        cutoff = (dt_util.utcnow() - timedelta(days=retention_days)).timestamp()
        counts_cutoff = min(cutoff, year_start(dt_util.now(), statistics_years).timestamp())
        removed = await self._run(self._purge, cutoff, max_entries, counts_cutoff)
        if removed:
            self._notify("reload", "")
        return removed

    async def async_pause_for_backup(self) -> None:
        """Write the WAL into the database file and hold every further access until resumed."""
        await self.async_flush()
        self._resume.clear()
        await self._run(self._checkpoint)
        self._executor.submit(self._wait_for_resume)

    def resume_after_backup(self) -> None:
        """Let the held accesses run again."""
        self._resume.set()

    def _submit(self, function: Callable[..., list[str]], *args: Any, change: str = "updated") -> None:
        """Run a write in the worker; it returns the ids of the records it changed, reported as `change`."""
        future = self._executor.submit(function, *args)
        self._pending.add(future)
        reported = None if _batched.get() else change
        future.add_done_callback(lambda done: self._done(done, reported))

    def _done(self, future: Future[list[str]], change: str | None) -> None:
        """Queue the change report before the write stops counting as pending, so it is queued once a flush returns."""
        if (error := future.exception()) is not None:
            _LOGGER.warning("Could not store a notification: %s", error)
        elif change is not None and self._loop is not None and self._listeners:
            for record_id in future.result():
                self._loop.call_soon_threadsafe(self._notify, change, record_id)
        self._pending.discard(future)

    def _notify(self, change: str, record_id: str) -> None:
        if _batched.get():
            return
        for listener in list(self._listeners):
            listener(change, record_id)

    async def _run[T](self, function: Callable[..., T], *args: Any) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._executor, function, *args)

    def _db(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("The Notification Journal database is not open")
        return self._connection

    def _open(self) -> bool:
        connection = sqlite3.connect(self._path, check_same_thread=False)
        try:
            created = self._migrate(connection)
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

    def _remove_migration_copies(self) -> None:
        """Remove the copies made before migrations: all but the latest, and that one after MIGRATION_COPY_DAYS."""
        database = Path(self._path)
        name = _migration_copy(database)
        try:
            copies = sorted(
                (int(match[1]), path) for path in database.parent.iterdir() if (match := name.fullmatch(path.name))
            )
        except OSError as error:
            _LOGGER.warning("Could not look for old copies of %s: %s", database, error)
            return
        expired = time.time() - MIGRATION_COPY_DAYS * 86400
        for index, (_, copy) in enumerate(copies):
            try:
                if index == len(copies) - 1 and copy.stat().st_mtime > expired:
                    continue
                copy.unlink()
            except OSError as error:
                _LOGGER.warning("Could not remove %s: %s", copy, error)
                continue
            _LOGGER.debug("Removed %s, a copy made before a schema migration", copy)

    def _migrate(self, connection: sqlite3.Connection) -> bool:
        """Create a new database, or bring an older one to SCHEMA_VERSION step by step after a backup.

        Return whether the database was created.
        """
        version = _user_version(connection)
        if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'notifications'").fetchone() is None:
            connection.executescript(SCHEMA)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            return True
        if version > SCHEMA_VERSION:
            raise NewerSchemaError(
                f"{self._path} has schema version {version}, this version of the integration knows "
                f"{SCHEMA_VERSION}; it was left untouched"
            )
        version = max(version, 1)
        if version == SCHEMA_VERSION:
            return False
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

    def _checkpoint(self) -> None:
        self._db().execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _wait_for_resume(self) -> None:
        if not self._resume.wait(BACKUP_PAUSE_LIMIT):
            _LOGGER.warning("Backup did not finish within %s seconds; recording continues", BACKUP_PAUSE_LIMIT)

    def _insert(self, record: NotificationRecord) -> list[str]:
        db = self._db()
        with db:
            cursor = db.execute(
                """INSERT INTO notifications (id, time, source, channel, title, message, data, recipients, origin,
                       origin_kind, origin_entity_id, context_id, status, error, grp, inner_calls, source_ref,
                       status_time, status_by, answers, origin_key, resent_from, unconfirmed)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                    json.dumps([asdict(c) for c in record.inner_calls]),
                    record.source_ref,
                    record.status_time.timestamp() if record.status_time else None,
                    json.dumps(asdict(record.status_by)) if record.status_by else None,
                    json.dumps([answer.as_dict() for answer in record.answers]),
                    origin_key(record.origin),
                    record.resent_from,
                    record.unconfirmed,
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
            calls = [*before.inner_calls, call]
            status = _next_status(before.status, before.error, before.unconfirmed, calls)
            record = replace(before, inner_calls=calls, status=status)
            db.execute(
                "UPDATE notifications SET inner_calls = json_insert(inner_calls, '$[#]', json(?)), status = ? "
                "WHERE rowid = ?",
                (json.dumps(asdict(call)), record.status.value, row[0]),
            )
            self._index(db, row[0], record)
            self._recount(db, before, record)
        return [record_id]

    def _mark_failed(self, record_id: str, channel: str | None, error: str, unconfirmed: bool) -> list[str]:
        db = self._db()
        if (record := self._get(record_id)) is None:
            return []
        calls, record_error, record_unconfirmed = record.inner_calls, record.error, record.unconfirmed
        if channel is not None and calls:
            failed = next(
                (
                    c
                    for c in calls
                    if c.channel == channel and not c.group and can_replace(c.error, c.unconfirmed, unconfirmed)
                ),
                None,
            )
            if failed is None:
                return []
            calls = [replace(c, error=error, unconfirmed=unconfirmed) if c is failed else c for c in calls]
        elif not can_replace(record_error, record_unconfirmed, unconfirmed) or _group_status(calls) in FAILED:
            return []
        else:
            record_error, record_unconfirmed = error, unconfirmed
        after = replace(
            record,
            status=_next_status(record.status, record_error, record_unconfirmed, calls),
            error=record_error,
            inner_calls=calls,
            unconfirmed=record_unconfirmed,
        )
        with db:
            db.execute(
                "UPDATE notifications SET status = ?, error = ?, inner_calls = ?, unconfirmed = ? WHERE id = ?",
                (
                    after.status.value,
                    record_error,
                    json.dumps([asdict(c) for c in calls]),
                    after.unconfirmed,
                    record_id,
                ),
            )
            self._recount(db, record, after)
        return [record_id]

    def _update_status(self, record_id: str, status: Status, time: datetime, by: Origin | None) -> list[str]:
        db = self._db()
        if (before := self._get(record_id)) is None:
            return []
        with db:
            self._write_status(db, before, status, time, by)
        return [record_id]

    def _close_tagged(self, close: TagClose) -> list[str]:
        db = self._db()
        rows = db.execute(
            "SELECT * FROM notifications WHERE source = ? AND status IN (?, ?) AND json_array_length(answers) = 0 "
            f"AND time <= ? AND {TAG_OF_ROW} = ?",
            (close.source, Status.SENT.value, Status.UNCONFIRMED.value, close.time.timestamp(), close.tag),
        ).fetchall()
        closed = []
        with db:
            for before in map(self._from_row, rows):
                if (reached := before.devices & close.companion) and reached <= close.devices:
                    self._write_status(db, before, close.status, close.time, close.by)
                    closed.append(before.id)
        return closed

    def _write_status(
        self, db: sqlite3.Connection, before: NotificationRecord, status: Status, time: datetime, by: Origin | None
    ) -> None:
        db.execute(
            "UPDATE notifications SET status = ?, status_time = ?, status_by = ? WHERE id = ?",
            (status.value, time.timestamp(), json.dumps(asdict(by)) if by else None, before.id),
        )
        self._recount(db, before, replace(before, status=status))

    def _add_answer(self, source: str, answer: Answer) -> str | None:
        db = self._db()
        offered = (
            "SELECT rowid, id FROM notifications WHERE source = ? AND time <= ? AND EXISTS "
            "(SELECT 1 FROM json_each(data, '$.data.actions') WHERE json_extract(value, '$.action') = ?)"
        )
        sent = answer.time.timestamp()
        newest = " ORDER BY time DESC, rowid DESC LIMIT 1"
        row = None
        if answer.user_id is not None:
            row = db.execute(
                f"{offered} AND rowid IN (SELECT notification FROM notification_users WHERE user_id = ?){newest}",
                (source, sent, answer.action, answer.user_id),
            ).fetchone()
        if row is None:
            row = db.execute(offered + newest, (source, sent, answer.action)).fetchone()
        if row is None:
            return None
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

    def _set_archived(self, record_ids: list[str], user_id: str, archived: bool, visible_to: str | None) -> int:
        db = self._db()
        marks = ", ".join("?" * len(record_ids))
        scope = f" AND {VISIBLE_TO_USER}" if visible_to else ""
        rows = db.execute(
            f"SELECT rowid FROM notifications WHERE id IN ({marks}){scope}",
            [*record_ids, *([visible_to] if visible_to else [])],
        ).fetchall()
        with db:
            if archived:
                now = dt_util.utcnow().timestamp()
                cursor = db.executemany(
                    "INSERT OR IGNORE INTO notification_archive (notification, user_id, time) VALUES (?, ?, ?)",
                    [(rowid, user_id, now) for (rowid,) in rows],
                )
            else:
                cursor = db.executemany(
                    "DELETE FROM notification_archive WHERE notification = ? AND user_id = ?",
                    [(rowid, user_id) for (rowid,) in rows],
                )
        return cursor.rowcount

    def _delete(self, record_id: str) -> bool:
        db = self._db()
        with db:
            return db.execute("DELETE FROM notifications WHERE id = ?", (record_id,)).rowcount > 0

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
        return Page(records=[self._from_row(row) for row in rows], total=total, groups=groups, days=days)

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

    def _stored_names(self, keys: str, params: list[Any]) -> dict[str, str | None]:
        """Return the name stored with the newest notification of each origin key the query `keys` selects."""
        rows = self._db().execute(
            f"""SELECT k.key, (SELECT json_extract(origin, '$.name') FROM notifications
                                WHERE origin_key = k.key ORDER BY time DESC LIMIT 1)
                FROM ({keys}) k""",
            params,
        )
        return dict(rows.fetchall())

    def _facets(self, user_id: str | None) -> dict[str, list[dict[str, str | None]]]:
        keys = "SELECT DISTINCT origin_key AS key FROM notifications"
        names = (
            self._stored_names(f"{keys} WHERE {VISIBLE_TO_USER}", [user_id])
            if user_id
            else self._stored_names(keys, [])
        )
        return {"origins": [{"id": key, "name": name} for key, name in names.items()]}

    def _statistics(
        self, user_id: str | None, current: tuple[float, float], compared: tuple[float, float]
    ) -> CountedRows:
        db = self._db()
        users = [ALL] if user_id is None else [user_id, EVERYONE]
        view = f"user_id IN ({', '.join('?' * len(users))})"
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
            names=self._stored_names("SELECT value AS key FROM json_each(?)", [json.dumps(keys)]),
        )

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
        )
