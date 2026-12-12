"""Mark a notification failed when the action that sent it raised an error inside an automation or script.

Home Assistant keeps the error of each step in the trace of the run; every notification sent by an automation or script
carries the key and run of that trace. The journal takes note of the run when a source records the notification, before
the action runs, and reads the trace whenever the automation or script writes its state, at the start and end of each
run. The Companion app's timeout waiting for its push server, raised by a call that reached one of its phones, leaves
the notification unconfirmed instead, as the push may have arrived; an error notify.send_message raised is each of its
devices'. Each failed step is used once; a run is forgotten once its trace
reads stopped, which Home Assistant marks a moment after the last state was written, so at a later check, or after a
day.

An automation without `id` stores no trace, but builds one while it runs. When a step's error ends the run, Home
Assistant logs it in the run's asyncio context, where that trace is still at hand: the notifications of the run, found
by the context it holds, are failed from it. An error a step continues on is seen only when a later one ends the run.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from homeassistant.components.trace.util import async_get_trace
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.trace import trace_get
from homeassistant.util import dt as dt_util

from .models import NotificationRecord, OriginKind
from .recipients import NOTIFY_DOMAIN, SEND_MESSAGE, push_unconfirmed
from .runs import run_context_id
from .sources import ATTR_MESSAGE, CALL_DOMAINS
from .sources.telegram import TELEGRAM_DOMAIN, TEXT_FIELDS
from .store import NotificationStore

FORGET_AFTER = timedelta(days=1)
AUTOMATION_LOGGER = "homeassistant.components.automation"
MAX_UNTRACED = 1000
"""Runs without a trace kept at most, with their notifications and errors; beyond them the oldest is forgotten."""

TraceRun = tuple[str, str]


@dataclass(slots=True)
class _Waiting:
    """The notifications a run sent that no failed step has claimed yet, the steps already looked at, and the failed
    steps of a run without trace whose notification is not known yet, each with the time its error was logged."""

    started: datetime
    records: list[NotificationRecord] = field(default_factory=list)
    seen: set[tuple[str, int]] = field(default_factory=set)
    unclaimed: list[tuple[dict[str, Any], datetime | None]] = field(default_factory=list)


class RunWatcher:
    """Waits for the runs that sent notifications and fails the notifications whose step raised."""

    def __init__(self, hass: HomeAssistant, store: NotificationStore) -> None:
        self._hass = hass
        self._store = store
        self._runs: dict[str, dict[TraceRun, _Waiting]] = {}
        self._tracking: dict[str, CALLBACK_TYPE] = {}
        self._checking: dict[str, asyncio.Task[None]] = {}
        self._due: set[str] = set()
        self._untraced: dict[str, _Waiting] = {}
        """The notifications of the runs of automations without trace, by context."""

    def start(self) -> CALLBACK_TYPE:
        """Start waiting; return how to stop."""
        handler = _RunFailedLog(self)
        logging.getLogger(AUTOMATION_LOGGER).addHandler(handler)
        stops = [
            self._store.on_add(self._added),
            async_track_time_interval(self._hass, self._forget, FORGET_AFTER / 24),
            lambda: logging.getLogger(AUTOMATION_LOGGER).removeHandler(handler),
        ]

        @callback
        def stop() -> None:
            for remove in [*stops, *self._tracking.values()]:
                remove()
            for task in self._checking.values():
                task.cancel()

        return stop

    @callback
    def _added(self, record: NotificationRecord) -> None:
        origin = record.origin
        if origin.imported:
            return
        if origin.kind is OriginKind.AUTOMATION and origin.entity_id and not origin.trace_key:
            waiting = self._untraced_waiting(record.context_id)
            waiting.records.append(record)
            self._claim(waiting, [])
            return
        if not (origin.entity_id and origin.trace_key and origin.run_id):
            return
        runs = self._runs.setdefault(origin.entity_id, {})
        runs.setdefault((origin.trace_key, origin.run_id), _Waiting(dt_util.utcnow())).records.append(record)
        if origin.entity_id not in self._tracking:
            self._tracking[origin.entity_id] = async_track_state_change_event(
                self._hass, origin.entity_id, self._state_changed
            )

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        self._due.add(entity_id)
        if entity_id not in self._checking:
            self._checking[entity_id] = self._hass.async_create_task(self._check(entity_id), eager_start=False)

    async def _check(self, entity_id: str) -> None:
        try:
            while entity_id in self._due:
                self._due.discard(entity_id)
                for run, waiting in list(self._runs.get(entity_id, {}).items()):
                    await self._check_run(entity_id, run, waiting)
        finally:
            self._checking.pop(entity_id, None)

    async def _check_run(self, entity_id: str, run: TraceRun, waiting: _Waiting) -> None:
        trace: dict[str, Any] | None
        try:
            # Home Assistant declares the trace's values as BaseTrace, but returns them as plain values.
            trace = cast(dict[str, Any], await async_get_trace(self._hass, *run))
        except KeyError:
            trace = None
        self._claim(waiting, _failed_steps((trace or {}).get("trace", {})))
        if trace is None or trace.get("state") == "stopped":
            self._drop(entity_id, run)

    def fail_untraced(
        self, context_id: str, steps: list[tuple[tuple[str, int], dict[str, Any]]], logged: datetime
    ) -> None:
        """Fail the notifications a run without trace sent in this context by the failed steps of its run, as logged
        at this time; a notification whose call reaches the journal only afterwards, as when the run was started while
        an event was being dispatched, once it does, if the call was made before."""
        self._claim(self._untraced_waiting(context_id), steps, logged)

    def _untraced_waiting(self, context_id: str) -> _Waiting:
        if (waiting := self._untraced.get(context_id)) is None:
            waiting = self._untraced[context_id] = _Waiting(dt_util.utcnow())
            if len(self._untraced) > MAX_UNTRACED:
                del self._untraced[next(iter(self._untraced))]
        return waiting

    def _claim(
        self, waiting: _Waiting, steps: list[tuple[tuple[str, int], dict[str, Any]]], logged: datetime | None = None
    ) -> None:
        """Fail the notification each failed step of a recorded action sent; a step is looked at once, except one of a
        run without trace (`logged`), which waits for a notification whose call was made before its error was logged.
        """
        for key, step in steps:
            if key not in waiting.seen:
                waiting.seen.add(key)
                if step["result"]["params"].get("domain") in CALL_DOMAINS:
                    waiting.unclaimed.append((step, logged))
        unclaimed, waiting.unclaimed = waiting.unclaimed, []
        for step, until in unclaimed:
            params = step["result"]["params"]
            records = [record for record in waiting.records if until is None or record.time <= until]
            if (record := _sent_by(records, params)) is None:
                if until is not None:
                    waiting.unclaimed.append((step, until))
                continue
            waiting.records.remove(record)
            error = step["error"]
            unconfirmed = push_unconfirmed(self._hass, record.devices, error)
            # An error notify.send_message raised for its notify entities is each of their devices'.
            each = (params.get("domain"), params.get("service")) == (NOTIFY_DOMAIN, SEND_MESSAGE)
            self._store.mark_failed(record.id, None, error, unconfirmed=unconfirmed, each=each)

    def _drop(self, entity_id: str, run: TraceRun) -> None:
        runs = self._runs.get(entity_id, {})
        runs.pop(run, None)
        if not runs:
            self._runs.pop(entity_id, None)
            if (untrack := self._tracking.pop(entity_id, None)) is not None:
                untrack()

    @callback
    def _forget(self, _now: datetime) -> None:
        oldest = dt_util.utcnow() - FORGET_AFTER
        for entity_id, runs in list(self._runs.items()):
            for run, waiting in list(runs.items()):
                if waiting.started < oldest:
                    self._drop(entity_id, run)
        for context_id, waiting in list(self._untraced.items()):
            if waiting.started < oldest:
                del self._untraced[context_id]


class _RunFailedLog(logging.Handler):
    """Reads the trace of a run of an automation without `id` when it logs an error, in the run's asyncio context."""

    def __init__(self, watcher: RunWatcher) -> None:
        super().__init__(logging.ERROR)
        self._watcher = watcher

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if (context_id := run_context_id(untraced=True)) is not None:
                trace = trace_get(clear=False) or {}
                steps = {path: [element.as_dict() for element in elements] for path, elements in trace.items()}
                logged = dt_util.utc_from_timestamp(record.created)
                self._watcher.fail_untraced(context_id, _failed_steps(steps), logged)
        except Exception:
            self.handleError(record)


def _failed_steps(trace: dict[str, list[dict[str, Any]]]) -> list[tuple[tuple[str, int], dict[str, Any]]]:
    """The steps of a trace (by path) that called an action and raised, each with its path and position as key."""
    return [
        ((path, index), step)
        for path, steps in trace.items()
        for index, step in enumerate(steps)
        if step.get("error") and isinstance((step.get("result") or {}).get("params"), dict)
    ]


def _sent_by(records: list[NotificationRecord], params: dict[str, Any]) -> NotificationRecord | None:
    """The notification a step's action call sent: the same action and the same text, else none.

    A notification's channel is the action that sent it, except for notify.send_message, whose channel holds the
    notify entities it targets.
    """
    domain, service = params.get("domain", ""), params.get("service", "")
    action = f"{domain}.{service}"
    field = TEXT_FIELDS.get(service, ATTR_MESSAGE) if domain == TELEGRAM_DOMAIN else ATTR_MESSAGE
    text = str((params.get("service_data") or {}).get(field) or "").strip()
    sends_message = action == f"{NOTIFY_DOMAIN}.{SEND_MESSAGE}"
    return next(
        (
            record
            for record in records
            if record.message.strip() == text
            and (record.channel == action or (sends_message and record.source == NOTIFY_DOMAIN))
        ),
        None,
    )
