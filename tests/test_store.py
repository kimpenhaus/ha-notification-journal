"""Tests of the SQLite store."""

import asyncio
import sqlite3
import threading
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.notification_journal import store as store_module
from custom_components.notification_journal.models import (
    ABSENT,
    Answer,
    Call,
    NotificationRecord,
    Origin,
    OriginKind,
    Recipient,
    RecipientKind,
    Status,
    members,
)
from custom_components.notification_journal.store import NotificationStore, Query, StatusFilter, TagClose

ANNA = Recipient(kind=RecipientKind.PERSON, id="person.anna", name="Anna", user_id="user-anna")
BEN = Recipient(kind=RecipientKind.PERSON, id="person.ben", name="Ben", user_id="user-ben")
DISPLAY = Recipient(kind=RecipientKind.ENTITY, id="notify.display", name="Kitchen display")
GARAGE = Origin(kind=OriginKind.AUTOMATION, entity_id="automation.garage", name="Garage door", run_id="r1")


def _record(record_id: str, message: str, recipients: list[Recipient], age: timedelta = timedelta(0), **kw):
    return NotificationRecord(
        id=record_id,
        time=dt_util.utcnow() - age,
        source="notify",
        channel=kw.pop("channel", "notify.phone"),
        title=kw.pop("title", None),
        message=message,
        data=kw.pop("data", None),
        recipients=recipients,
        origin=kw.pop("origin", GARAGE),
        context_id=f"ctx-{record_id}",
        **kw,
    )


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[NotificationStore]:
    """An open store in a temporary file."""
    store = NotificationStore(str(tmp_path / "history.db"))
    await store.async_open()
    yield store
    await store.async_close()


async def _ids(store: NotificationStore, **query) -> list[str]:
    await store.async_flush()
    return [r.id for r in (await store.async_query(Query(**query))).records]


async def test_round_trip_keeps_every_field(store: NotificationStore) -> None:
    record = _record(
        "a",
        "Door open",
        [ANNA],
        title="Garage",
        data={"data": {"tag": "garage"}},
        group="notify.family",
        status=Status.FAILED,
        error="rate limited",
        inner_calls=[Call(channel="notify.phone_anna", recipients=[ANNA], context_id="ctx-inner")],
    )
    store.add(record)
    await store.async_flush()

    assert await store.async_get("a") == record


async def test_records_survive_reopening(tmp_path: Path) -> None:
    path = str(tmp_path / "history.db")
    first = NotificationStore(path)
    await first.async_open()
    first.add(_record("a", "kept", [ANNA]))
    await first.async_close()

    second = NotificationStore(path)
    await second.async_open()
    assert await _ids(second) == ["a"]
    await second.async_close()


async def test_newest_first_paging_and_total(store: NotificationStore) -> None:
    for index, age in enumerate([3, 1, 2]):
        store.add(_record(f"r{index}", "x", [ANNA], age=timedelta(minutes=age)))
    await store.async_flush()

    assert await _ids(store) == ["r1", "r2", "r0"]
    assert await _ids(store, newest_first=False) == ["r0", "r2", "r1"]
    page = await store.async_query(Query(limit=2, offset=1))
    assert ([r.id for r in page.records], page.total) == (["r2", "r0"], 3)


async def test_user_sees_only_records_addressed_to_them(store: NotificationStore) -> None:
    store.add(_record("anna", "a", [ANNA]))
    store.add(_record("both", "b", [ANNA, BEN]))
    store.add(_record("display", "c", [DISPLAY]))
    store.add(_record("group", "d", [], inner_calls=[Call("notify.phone_ben", [BEN], "ctx")]))

    assert set(await _ids(store, user_id="user-ben")) == {"both", "group"}
    assert set(await _ids(store, user_id="user-anna")) == {"anna", "both"}


async def test_inner_call_added_later_is_visible_and_searchable(store: NotificationStore) -> None:
    store.add(_record("g", "Dinner", [], group="notify.family"))
    store.add_inner_call("g", Call("notify.phone_ben", [BEN], "ctx-1"))
    store.add_inner_call("g", Call("notify.display", [DISPLAY], "ctx-2"))
    store.add_inner_call("missing", Call("notify.phone_ben", [BEN], "ctx-3"))

    assert await _ids(store, user_id="user-ben") == ["g"]
    assert await _ids(store, text="kitchen") == ["g"]
    record = await store.async_get("g")
    assert [c.channel for c in record.inner_calls] == ["notify.phone_ben", "notify.display"]


async def test_full_text_search(store: NotificationStore) -> None:
    store.add(_record("a", "The garage door is open", [ANNA], title="Garage"))
    store.add(_record("b", "Washing machine finished", [BEN], origin=Origin(kind=OriginKind.UNKNOWN)))

    assert await _ids(store, text="gar") == ["a"]
    assert await _ids(store, text="machine ben") == ["b"]
    assert await _ids(store, text="Garage door") == ["a"]
    assert await _ids(store, text='"quoted') == []


async def test_filters(store: NotificationStore) -> None:
    store.add(
        _record("a", "x", [ANNA], channel="notify.phone_anna", age=timedelta(days=2), data={"data": {"tag": "door"}})
    )
    store.add(_record("b", "x", [ANNA], group="notify.family", channel="notify.family", status=Status.FAILED))
    store.add(_record("c", "x", [BEN], origin=Origin(kind=OriginKind.SCRIPT, entity_id="script.night")))

    assert await _ids(store, channel="notify.family") == ["b"]
    assert await _ids(store, status=StatusFilter.FAILED) == ["b"]
    assert await _ids(store, origin="script.night") == ["c"]
    assert await _ids(store, tag="door") == ["a"]
    assert await _ids(store, origin="automation.garage") == ["b", "a"]
    assert set(await _ids(store, since=dt_util.utcnow() - timedelta(days=1))) == {"b", "c"}
    assert await _ids(store, until=dt_util.utcnow() - timedelta(days=1)) == ["a"]


async def test_group_by_origin_sorts_within_each_origin(store: NotificationStore) -> None:
    alarm = Origin(kind=OriginKind.AUTOMATION, entity_id="automation.alarm", name="Alarm")
    by_hand = Origin(kind=OriginKind.USER, user_id="someone")
    weather = Origin(kind=OriginKind.INTEGRATION, name="Weather Coach", integration="weather_coach")
    tracker = Origin(kind=OriginKind.INTEGRATION, name="Parcel Tracker", integration="parcel_tracker")
    store.add(_record("garage-old", "a", [], age=timedelta(minutes=5)))
    store.add(_record("alarm", "b", [], age=timedelta(minutes=4), origin=alarm))
    store.add(_record("hand", "c", [], age=timedelta(minutes=3), origin=by_hand))
    store.add(_record("weather", "e", [], age=timedelta(minutes=3), origin=weather))
    store.add(_record("tracker", "f", [], age=timedelta(minutes=3), origin=tracker))
    store.add(_record("garage-new", "d", [], age=timedelta(minutes=2)))
    await store.async_flush()

    page = await store.async_query(Query(group_by_origin=True))
    assert [r.id for r in page.records] == ["alarm", "garage-new", "garage-old", "tracker", "weather", "hand"]
    assert page.groups == {
        "automation.alarm": 1,
        "automation.garage": 2,
        "integration.parcel_tracker": 1,
        "integration.weather_coach": 1,
        "user": 1,
    }
    ascending = await _ids(store, group_by_origin=True, newest_first=False, limit=2, offset=1)
    assert ascending == ["garage-old", "garage-new"]
    assert (await store.async_query(Query())).groups is None


async def test_archive_is_per_user(store: NotificationStore) -> None:
    store.add(_record("one", "a", [], age=timedelta(minutes=2)))
    store.add(_record("two", "b", [], age=timedelta(minutes=1)))
    await store.async_flush()

    assert await store.async_set_archived(["one", "missing"], "anna", archived=True, visible_to=None) == 1
    assert await _ids(store, archive_user_id="anna") == ["two"]
    assert await _ids(store, archive_user_id="anna", archived=True) == ["one"]
    assert await _ids(store, archive_user_id="ben") == ["two", "one"]
    assert await store.async_set_archived(["one"], "anna", archived=False, visible_to=None) == 1
    assert await _ids(store, archive_user_id="anna") == ["two", "one"]


async def test_purge_by_age_and_maximum(store: NotificationStore) -> None:
    for index in range(5):
        store.add(_record(f"r{index}", "x", [ANNA], age=timedelta(days=index * 10)))
    await store.async_flush()

    assert await store.async_purge(retention_days=25, max_entries=2, statistics_years=2) == 3
    assert await _ids(store) == ["r0", "r1"]
    assert await _ids(store, user_id="user-anna") == ["r0", "r1"]
    assert await _ids(store, text="x") == ["r0", "r1"]


async def test_backup_pause_holds_writes_until_resumed(store: NotificationStore, tmp_path: Path) -> None:
    store.add(_record("before", "x", [ANNA]))
    await store.async_pause_for_backup()

    assert (tmp_path / "history.db-wal").stat().st_size == 0
    store.add(_record("during", "x", [ANNA]))
    store.resume_after_backup()

    assert await _ids(store) == ["during", "before"]


async def test_reads_during_a_backup_see_the_journal_as_it_started(store: NotificationStore) -> None:
    store.add(_record("before", "x", [ANNA]))
    await store.async_pause_for_backup()
    store.add(_record("during", "x", [ANNA]))

    async with asyncio.timeout(5):
        assert [r.id for r in (await store.async_query(Query())).records] == ["before"]
        assert await store.async_get("during") is None
    store.resume_after_backup()

    assert await _ids(store) == ["during", "before"]


async def test_a_write_right_after_the_pause_waits_for_the_backup(store: NotificationStore, tmp_path: Path) -> None:
    store.add(_record("before", "x", [ANNA]))
    await store.async_flush()

    pausing = asyncio.create_task(store.async_pause_for_backup())
    await asyncio.sleep(0)
    store.add(_record("during", "x", [ANNA]))
    await pausing

    assert (tmp_path / "history.db-wal").stat().st_size == 0
    store.resume_after_backup()
    assert await _ids(store) == ["during", "before"]


async def test_reads_during_a_second_backup_see_what_was_written_between(store: NotificationStore) -> None:
    await store.async_pause_for_backup()
    await store.async_query(Query())
    store.resume_after_backup()
    store.add(_record("between", "x", [ANNA]))
    await store.async_pause_for_backup()

    async with asyncio.timeout(5):
        assert await _ids(store) == ["between"]
    store.resume_after_backup()


async def test_a_backup_starting_while_the_store_closes_holds_nothing(tmp_path: Path) -> None:
    store = NotificationStore(str(tmp_path / "history.db"))
    await store.async_open()
    store.add(_record("before", "x", [ANNA]))
    pausing = asyncio.create_task(store.async_pause_for_backup())
    await asyncio.sleep(0)

    async with asyncio.timeout(5):
        await store.async_close()
        await pausing


async def test_a_failed_checkpoint_ends_the_pause(store: NotificationStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "_checkpoint", fail)
    with pytest.raises(sqlite3.OperationalError):
        await store.async_pause_for_backup()

    store.add(_record("after", "x", [ANNA]))
    async with asyncio.timeout(5):
        assert await _ids(store) == ["after"]


async def test_a_pause_cancelled_before_it_began_holds_nothing(store: NotificationStore) -> None:
    busy = threading.Event()
    store._executor.submit(busy.wait)
    try:
        pausing = asyncio.create_task(store.async_pause_for_backup())
        await asyncio.sleep(0)
        pausing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pausing
        assert not store._resume.is_set()
    finally:
        busy.set()

    store.add(_record("after", "x", [ANNA]))
    async with asyncio.timeout(5):
        assert await _ids(store) == ["after"]


async def test_a_pause_cancelled_before_it_began_does_not_end_a_newer_one(store: NotificationStore) -> None:
    busy = threading.Event()
    store._executor.submit(busy.wait)
    try:
        cancelled = asyncio.create_task(store.async_pause_for_backup())
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        store.resume_after_backup()
        pausing = asyncio.create_task(store.async_pause_for_backup())
        await asyncio.sleep(0)
        assert not store._resume.is_set()
    finally:
        busy.set()
    await pausing

    store.add(_record("during", "x", [ANNA]))
    assert await store.async_get("during") is None
    store.resume_after_backup()
    assert await _ids(store) == ["during"]


async def test_a_backup_past_its_limit_lets_writes_and_reads_go_on(
    store: NotificationStore, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(store_module, "BACKUP_PAUSE_LIMIT", 0.01)
    await store.async_pause_for_backup()

    store.add(_record("during", "x", [ANNA]))
    async with asyncio.timeout(5):
        assert await _ids(store) == ["during"]
    assert "Backup did not finish" in caplog.text


async def test_closing_after_a_backup_writes_the_wal_into_the_database(tmp_path: Path) -> None:
    store = NotificationStore(str(tmp_path / "history.db"))
    await store.async_open()
    try:
        store.add(_record("before", "x", [ANNA]))
        await store.async_pause_for_backup()
        await store.async_query(Query())
        store.resume_after_backup()
        store.add(_record("after", "x", [ANNA]))
        await store.async_flush()
    finally:
        await store.async_close()

    assert not (tmp_path / "history.db-wal").exists()


async def test_search_ignores_words_without_letters_or_digits(store: NotificationStore) -> None:
    store.add(_record("a", "Garage door open", [ANNA]))
    await store.async_flush()

    assert await _ids(store, text="Garage - door") == ["a"]
    assert await _ids(store, text="&") == ["a"]


async def test_purge_tells_listeners(store: NotificationStore) -> None:
    changes: list[tuple[str, str]] = []
    store.async_add_listener(lambda change, record_id: changes.append((change, record_id)))
    store.add(_record("old", "Old", [ANNA], age=timedelta(days=40)))
    await store.async_flush()
    changes.clear()

    assert await store.async_purge(30, 1000, 2) == 1
    assert changes == [("reload", "")]


async def test_status_filters(store: NotificationStore) -> None:
    store.add(_record("failed", "x", [ANNA], status=Status.FAILED, age=timedelta(minutes=3)))
    failed = [Call("notify.phone_anna", [ANNA], "c1"), Call("notify.phone_ben", [BEN], "c2", error="Error")]
    unsure = [Call("notify.phone_anna", [ANNA], "c1"), Call("notify.phone_ben", [BEN], "c2", TIMEOUT, unconfirmed=True)]
    store.add(_record("mixed", "x", [ANNA, BEN], status=Status.MIXED, inner_calls=failed, age=timedelta(minutes=2)))
    store.add(_record("unsure", "x", [ANNA, BEN], status=Status.MIXED, inner_calls=unsure, age=timedelta(minutes=2)))
    # Anna's phone reached twice, once with an error: it has the best state of its calls, so nothing failed.
    twice = [*unsure, Call("notify.phone_anna", [ANNA], "c3", error="Error")]
    store.add(_record("twice", "x", [ANNA, BEN], status=Status.MIXED, inner_calls=twice, age=timedelta(minutes=2)))
    answered = [Answer(action="open", time=dt_util.utcnow(), user_id="user-ben")]
    store.add(_record("answered", "x", [ANNA, BEN], answers=answered, age=timedelta(minutes=1)))
    store.add(_record("unconfirmed", "x", [ANNA], status=Status.UNCONFIRMED, age=timedelta(seconds=30)))
    store.add(_record("sent", "x", [ANNA]))

    assert await _ids(store, status=StatusFilter.FAILED) == ["mixed", "failed"]
    assert await _ids(store, status=StatusFilter.UNCONFIRMED) == ["unconfirmed", "twice", "unsure"]
    assert await _ids(store, status=StatusFilter.ANSWERED) == ["answered"]
    assert await _ids(store, status=StatusFilter.ANSWERED, user_id="user-ben") == ["answered"]
    assert await _ids(store, status=StatusFilter.ANSWERED, user_id="user-anna") == []


def _tagged(record_id: str, channel: str, age: int, tag: str = "door", **kw) -> NotificationRecord:
    return _record(
        record_id, "x", [ANNA], channel=channel, data={"data": {"tag": tag}}, age=timedelta(minutes=age), **kw
    )


def _tagged_family(record_id: str, age: int, **kw) -> NotificationRecord:
    calls = [
        Call("notify.phone_anna", [ANNA], "c1"),
        Call("notify.kids", [], "c2", group=True),
        Call("notify.phone_ben", [BEN], "c3"),
    ]
    return _tagged(record_id, "notify.family", age, group="notify.family", inner_calls=calls, **kw)


def _states(record: NotificationRecord | None) -> dict[str, Status]:
    assert record is not None
    return {call.channel: call.state for call in record.inner_calls if not call.group}


ANNAS_PHONE = frozenset({"notify.phone_anna"})
BOTH_PHONES = frozenset({"notify.phone_anna", "notify.phone_ben"})


async def test_tag_close_ends_each_phone_that_still_shows_it(store: NotificationStore) -> None:
    store.add(_tagged("phone", "notify.phone_anna", 7))
    store.add(_tagged("other_tag", "notify.phone_anna", 6, tag="window"))
    store.add(_tagged("other_device", "notify.phone_ben", 6))
    store.add(_tagged("failed", "notify.phone_anna", 5, status=Status.FAILED))
    store.add(_tagged("unconfirmed", "notify.phone_anna", 5, status=Status.UNCONFIRMED))
    store.add(_tagged("answered", "notify.phone_anna", 4, answers=[Answer(action="ok", time=dt_util.utcnow())]))
    store.add(_tagged_family("family", 3))
    store.add(_tagged("newer", "notify.phone_anna", 2))
    by = Origin(kind=OriginKind.USER, user_id="user-anna")
    when = dt_util.utcnow() - timedelta(minutes=2)

    store.close_tagged(TagClose("notify", "door", ANNAS_PHONE, Status.REPLACED, when, by, record_id="newer"))
    await store.async_flush()

    phone = await store.async_get("phone")
    assert phone is not None
    assert (phone.status, phone.status_time, phone.status_by) == (Status.REPLACED, when, by)
    statuses = {r.id: r.status for r in (await store.async_query(Query())).records}
    assert statuses == {
        "phone": Status.REPLACED,
        "other_tag": Status.SENT,
        "other_device": Status.SENT,
        "failed": Status.FAILED,
        "unconfirmed": Status.REPLACED,
        "answered": Status.REPLACED,
        "family": Status.MIXED,
        "newer": Status.SENT,
    }
    family = await store.async_get("family")
    assert _states(family) == {"notify.phone_anna": Status.REPLACED, "notify.phone_ben": Status.SENT}
    assert family is not None
    anna = family.inner_calls[0]
    assert (anna.ended_time, anna.ended_by) == (when, by)
    newer = await store.async_get("newer")
    assert newer is not None
    assert sorted(newer.replaces) == ["answered", "family", "phone", "unconfirmed"]

    store.close_tagged(TagClose("notify", "door", BOTH_PHONES, Status.WITHDRAWN, dt_util.utcnow(), by))
    await store.async_flush()

    statuses = {r.id: r.status for r in (await store.async_query(Query())).records}
    assert statuses["other_device"] == statuses["newer"] == Status.WITHDRAWN
    # Anna's phone shows the newer one only: what was replaced there stays replaced.
    assert statuses["family"] == Status.MIXED
    assert _states(await store.async_get("family")) == {
        "notify.phone_anna": Status.REPLACED,
        "notify.phone_ben": Status.WITHDRAWN,
    }


async def test_tag_close_leaves_newer_records_alone(store: NotificationStore) -> None:
    store.add(_tagged("live", "notify.phone_anna", 0))
    replayed = dt_util.utcnow() - timedelta(days=3)

    store.close_tagged(TagClose("notify", "door", ANNAS_PHONE, Status.REPLACED, replayed, GARAGE))
    await store.async_flush()

    live = await store.async_get("live")
    assert live is not None
    assert live.status == Status.SENT


async def test_failed_push_of_the_newer_call_reopens_what_it_ended_there(store: NotificationStore) -> None:
    store.add(_tagged("phone", "notify.phone_ben", 4, status=Status.UNCONFIRMED, error=TIMEOUT, unconfirmed=True))
    store.add(_tagged_family("family", 3))
    store.add(_tagged("newer", "notify.family", 1))
    close = TagClose("notify", "door", BOTH_PHONES, Status.REPLACED, dt_util.utcnow(), GARAGE, record_id="newer")
    store.close_tagged(close)

    store.reopen_tagged(close, "notify.phone_ben")
    await store.async_flush()

    phone = await store.async_get("phone")
    assert phone is not None
    assert (phone.status, phone.status_time, phone.status_by) == (Status.UNCONFIRMED, None, None)
    assert _states(await store.async_get("family")) == {
        "notify.phone_anna": Status.REPLACED,
        "notify.phone_ben": Status.SENT,
    }
    newer = await store.async_get("newer")
    assert newer is not None
    assert newer.replaces == ["family"]

    store.reopen_tagged(close, "notify.phone_anna")
    await store.async_flush()

    family = await store.async_get("family")
    assert family is not None
    assert (family.status, family.status_time, family.status_by) == (Status.SENT, None, None)
    newer = await store.async_get("newer")
    assert newer is not None
    assert newer.replaces == []


def _closed_by(store: NotificationStore, record: NotificationRecord) -> TagClose:
    """Add a tagged record and end the earlier ones with its tag on its phones, as the notify source does."""
    store.add(record)
    phones = frozenset(c.channel for c in members(record.inner_calls)) or frozenset({record.channel})
    close = TagClose("notify", "door", phones, Status.REPLACED, record.time, GARAGE, record.id)
    store.close_tagged(close)
    return close


async def test_a_failure_reported_after_a_later_call_leaves_what_that_call_ended(store: NotificationStore) -> None:
    store.add(_tagged("first", "notify.phone_anna", 3))
    second = _closed_by(store, _tagged("second", "notify.phone_anna", 2))
    third = _closed_by(store, _tagged("third", "notify.phone_anna", 1))

    store.mark_failed("second", None, "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    first, second, third_record = [await store.async_get(id) for id in ("first", "second", "third")]
    assert first is not None and second is not None and third_record is not None
    assert (first.status, first.status_time) == (Status.REPLACED, third.time)
    assert (second.status, second.replaces, third_record.replaces) == (Status.FAILED, [], ["first"])


async def test_a_failure_reported_after_a_later_call_unlinks_it_without_an_earlier_one(
    store: NotificationStore,
) -> None:
    second = _closed_by(store, _tagged("second", "notify.phone_anna", 2))
    _closed_by(store, _tagged("third", "notify.phone_anna", 1))

    store.mark_failed("second", None, "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    third = await store.async_get("third")
    assert third is not None
    assert third.replaces == []


async def test_a_failure_reported_after_a_later_call_that_raised_gives_back_what_it_ended(
    store: NotificationStore,
) -> None:
    store.add(_tagged("first", "notify.phone_anna", 3))
    second = _closed_by(store, _tagged("second", "notify.phone_anna", 2))
    _closed_by(store, _tagged("third", "notify.phone_anna", 1))
    store.mark_failed("third", None, "Raised in the trace")

    store.mark_failed("second", None, "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    first = await store.async_get("first")
    assert first is not None
    assert (first.status, first.status_time) == (Status.SENT, None)


async def test_a_failure_reported_after_an_unrecorded_withdraw_leaves_it_withdrawn(store: NotificationStore) -> None:
    store.add(_tagged("first", "notify.phone_anna", 3))
    second = _closed_by(store, _tagged("second", "notify.phone_anna", 2))
    when = dt_util.utcnow() - timedelta(minutes=1)
    store.close_tagged(TagClose("notify", "door", ANNAS_PHONE, Status.WITHDRAWN, when, GARAGE))

    store.mark_failed("second", None, "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    first = await store.async_get("first")
    assert first is not None
    assert (first.status, first.status_time) == (Status.WITHDRAWN, when)


async def test_a_failure_reported_after_a_later_failure_gives_back_what_it_ended(store: NotificationStore) -> None:
    store.add(_tagged("first", "notify.phone_anna", 3))
    second = _closed_by(store, _tagged("second", "notify.phone_anna", 2))
    third = _closed_by(store, _tagged("third", "notify.phone_anna", 1))

    store.mark_failed("third", None, "Unknown device")
    store.reopen_tagged(third, "notify.phone_anna")
    store.mark_failed("second", None, "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    first = await store.async_get("first")
    assert first is not None
    assert (first.status, first.status_time) == (Status.SENT, None)


async def test_a_failure_reported_after_a_later_call_keeps_its_link_where_it_arrived(store: NotificationStore) -> None:
    store.add(_tagged_family("first", 3))
    second = _closed_by(store, _tagged_family("second", 2))
    _closed_by(store, _tagged_family("third", 1))

    store.mark_failed("second", "notify.phone_ben", "Unknown device")
    store.reopen_tagged(second, "notify.phone_ben")
    await store.async_flush()

    assert _states(await store.async_get("first")) == {
        "notify.phone_anna": Status.REPLACED,
        "notify.phone_ben": Status.REPLACED,
    }
    assert _states(await store.async_get("second")) == {
        "notify.phone_anna": Status.REPLACED,
        "notify.phone_ben": Status.FAILED,
    }
    assert [(await store.async_get(id)).replaces for id in ("second", "third")] == [["first"], ["second", "first"]]

    store.mark_failed("second", "notify.phone_anna", "Unknown device")
    store.reopen_tagged(second, "notify.phone_anna")
    await store.async_flush()

    second_record, third_record = [await store.async_get(id) for id in ("second", "third")]
    assert second_record is not None and third_record is not None
    assert (second_record.status, second_record.replaces) == (Status.FAILED, [])
    assert third_record.replaces == ["first"]


async def test_reopen_leaves_what_another_call_ended(store: NotificationStore) -> None:
    store.add(_tagged("phone", "notify.phone_anna", 3))
    store.add(_tagged_family("family", 3))
    earlier = TagClose("notify", "door", BOTH_PHONES, Status.REPLACED, dt_util.utcnow() - timedelta(minutes=2), GARAGE)
    store.close_tagged(earlier)
    later = replace(earlier, time=dt_util.utcnow() - timedelta(minutes=1))
    store.add(_tagged("bens", "notify.phone_ben", 2))
    store.close_tagged(later)

    store.reopen_tagged(later, "notify.phone_anna")
    await store.async_flush()

    bens = await store.async_get("bens")
    assert bens is not None
    assert (bens.status, bens.status_time) == (Status.REPLACED, later.time)

    phone = await store.async_get("phone")
    assert phone is not None
    assert (phone.status, phone.status_time) == (Status.REPLACED, earlier.time)
    family = await store.async_get("family")
    assert family is not None
    assert (family.status, family.status_time) == (Status.REPLACED, earlier.time)


TIMEOUT = "Timeout sending notification to Ben's phone"


def _family(record_id: str, **kw) -> NotificationRecord:
    calls = [Call("notify.phone_anna", [ANNA], "c1"), Call("notify.phone_ben", [BEN], "c2")]
    return _record(record_id, "x", [], channel="notify.family", group="notify.family", inner_calls=calls, **kw)


async def test_a_failure_takes_the_place_of_an_unconfirmed_push(store: NotificationStore) -> None:
    store.add(_record("phone", "x", [BEN]))
    store.add(_family("family"))
    for record_id, channel in (("phone", None), ("family", "notify.phone_ben")):
        store.mark_failed(record_id, channel, TIMEOUT, unconfirmed=True)
        store.mark_failed(record_id, channel, "Rate limit exceeded")
    store.mark_failed("phone", None, TIMEOUT, unconfirmed=True)
    await store.async_flush()

    phone, family = await store.async_get("phone"), await store.async_get("family")
    assert (phone.status, phone.error, phone.unconfirmed) == (Status.FAILED, "Rate limit exceeded", False)
    assert family.status == Status.MIXED
    assert [(c.error, c.unconfirmed) for c in family.inner_calls] == [(None, False), ("Rate limit exceeded", False)]


async def test_an_unconfirmed_push_keeps_a_later_status(store: NotificationStore) -> None:
    store.add(_record("phone", "x", [BEN], status=Status.REPLACED))
    store.mark_failed("phone", None, TIMEOUT, unconfirmed=True)
    await store.async_flush()

    phone = await store.async_get("phone")
    assert (phone.status, phone.unconfirmed) == (Status.REPLACED, True)


async def test_a_late_member_call_keeps_a_failure_of_the_notification(store: NotificationStore) -> None:
    store.add(_family("family"))
    store.mark_failed("family", "notify.phone_ben", TIMEOUT, unconfirmed=True)
    store.mark_failed("family", None, "Group failed")
    store.add_inner_call("family", Call("notify.phone_carl", [], "c3"))
    await store.async_flush()

    assert (await store.async_get("family")).status == Status.FAILED


async def test_a_failure_is_reported_only_when_a_device_newly_failed(
    hass: HomeAssistant, store: NotificationStore
) -> None:
    changes: list[tuple[str, str]] = []
    store.async_add_listener(lambda change, record_id: changes.append((change, record_id)))
    # Ben's phone reached twice: one call failing leaves it sent, the second failing fails it.
    calls = [*_family("x").inner_calls, Call("notify.phone_ben", [BEN], "c3")]
    store.add(_record("twice", "x", [], channel="notify.house", group="notify.house", inner_calls=calls))
    await store.async_flush()
    await hass.async_block_till_done()
    changes.clear()

    store.mark_failed("twice", "notify.phone_ben", "Error")
    await store.async_flush()
    await hass.async_block_till_done()
    first = (await store.async_get("twice")).status
    store.mark_failed("twice", "notify.phone_ben", "Error")
    await store.async_flush()
    await hass.async_block_till_done()

    assert first == Status.SENT
    assert changes == [("updated", "twice"), ("failed", "twice")]
    assert (await store.async_get("twice")).counts_as == Status.FAILED


async def test_a_device_reached_again_and_sent_is_sent(store: NotificationStore) -> None:
    store.add(_family("family"))
    store.mark_failed("family", "notify.phone_ben", "Error")
    store.add_inner_call("family", Call("notify.phone_ben", [BEN], "c3"))
    await store.async_flush()

    record = await store.async_get("family")
    assert (record.status, record.counts_as) == (Status.SENT, None)


async def test_an_error_raised_for_entities_spares_the_others_once_one_failed(store: NotificationStore) -> None:
    def calls(error: str) -> list[Call]:
        return [Call("notify.tv", [], "c1", error=error), Call("notify.display", [], "c2")]

    store.add(
        _record("raised", "x", [], channel="notify.tv,notify.display", inner_calls=calls("Error"), status=Status.MIXED)
    )
    store.add(
        _record(
            "absent",
            "x",
            [],
            channel="notify.tv,notify.display",
            inner_calls=calls(f"{ABSENT}notify.tv"),
            status=Status.MIXED,
        )
    )
    for record_id in ("raised", "absent"):
        store.mark_failed(record_id, None, "Bad request", each=True)
    await store.async_flush()

    raised, absent = await store.async_get("raised"), await store.async_get("absent")
    assert [call.error for call in raised.inner_calls] == ["Error", None]
    assert [call.error for call in absent.inner_calls] == [f"{ABSENT}notify.tv", "Bad request"]


async def test_a_group_logged_failure_marks_the_call_that_group_made(store: NotificationStore) -> None:
    calls = [
        Call("notify.pager", [], "c1", parent="notify.family"),
        Call("notify.pager", [], "c2", parent="notify.kids"),
    ]
    store.add(_record("twice", "x", [], channel="notify.house", group="notify.house", inner_calls=calls))
    store.fail_member("twice", Call("notify.pager", [], "", error="Offline", parent="notify.family"))
    await store.async_flush()

    record = await store.async_get("twice")
    assert [(call.parent, call.error) for call in record.inner_calls] == [
        ("notify.family", "Offline"),
        ("notify.kids", None),
    ]


async def test_a_late_call_of_a_member_a_group_logged_keeps_its_error(store: NotificationStore) -> None:
    store.add(_family("family"))
    store.fail_member("family", Call("notify.pager", [], "", error="The pager is offline"))
    store.add_inner_call("family", Call("notify.pager", [], "c3"))
    await store.async_flush()

    record = await store.async_get("family")
    assert [(call.channel, call.context_id, call.error) for call in record.inner_calls][2:] == [
        ("notify.pager", "c3", "The pager is offline")
    ]
    assert record.counts_as == Status.FAILED


async def test_a_user_sees_an_origin_named_as_in_their_own_notifications(store: NotificationStore) -> None:
    lamp = Origin(kind=OriginKind.AUTOMATION, entity_id="automation.lamp", name="Hall lamp")
    store.add(_record("bens", "a", [BEN], age=timedelta(minutes=2), origin=lamp))
    store.add(_record("annas", "b", [ANNA], age=timedelta(minutes=1), origin=replace(lamp, name="Bedroom lamp")))
    await store.async_flush()

    assert await store.async_origin_names("user-ben") == {"automation.lamp": "Hall lamp"}
    assert (await store.async_statistics("user-ben", (0, 4e9), (0, 0))).names == {"automation.lamp": "Hall lamp"}
    assert await store.async_origin_names(None) == {"automation.lamp": "Bedroom lamp"}


async def test_of_two_notifications_at_the_same_time_the_later_one_names_the_origin(
    store: NotificationStore,
) -> None:
    first = _record("first", "a", [ANNA], origin=replace(GARAGE, name="First name"))
    store.add(first)
    store.add(replace(_record("second", "b", [ANNA], origin=replace(GARAGE, name="Second name")), time=first.time))
    await store.async_flush()

    assert await store.async_origin_names(None) == {"automation.garage": "Second name"}
