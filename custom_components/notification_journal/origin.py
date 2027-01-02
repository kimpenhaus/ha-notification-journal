"""Find out what sent a notification."""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime

from homeassistant.components.persistent_notification import DOMAIN as PN_DOMAIN
from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.components.trace.models import BaseTrace
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.frame import MissingIntegrationFrame, get_integration_frame
from homeassistant.helpers.trace import trace_id_get
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

from .const import DOMAIN, INTEGRATION_KEY_PREFIX
from .models import Origin, OriginKind
from .runs import Run, context_runs, run_context_id, untraced_variable

_LOGGER = logging.getLogger(__name__)

KINDS = {"automation": OriginKind.AUTOMATION, "script": OriginKind.SCRIPT}
KIND_KEYS = frozenset(kind.value for kind in OriginKind)
NOT_CALLERS = {DOMAIN, PN_DOMAIN}
"""Integrations on the stack that only pass a notification on: this one, and the bell reporting a change."""

replayed_origins: ContextVar[dict[str, Origin] | None] = ContextVar(
    "notification_journal_replayed_origins", default=None
)
"""Set while events from the recorder are replayed: the automations and scripts that ran, by context; the origin of
a replayed call comes from its recorded context instead of the trace and the call stack of the time."""


def resolve_origin(hass: HomeAssistant, context: Context, fired: datetime | None = None) -> Origin:
    """Return the origin of a service call that is running right now, fired at this time if known.

    The automation or script that made the call is the run in its context (`_run`). Without one, the user of the
    context, else the integration on the call stack: the listeners of the call_service event usually run inside the
    call.
    """
    if (replayed := replayed_origins.get()) is not None:
        return _replayed_origin(replayed, context)
    try:
        run = _run(hass, context, fired)
    except AttributeError, LookupError, TypeError:
        # An update of Home Assistant changed the traces (`internals` reports it); the call is recorded nevertheless.
        _LOGGER.debug("Could not read the traces", exc_info=True)
        run = None
    if run is not None:
        state = hass.states.get(run.entity_id) if run.entity_id else None
        return Origin(
            kind=run.kind,
            entity_id=run.entity_id,
            name=state.name if state else run.name or run.entity_id,
            trace_key=run.trace_key,
            run_id=run.run_id,
            user_id=context.user_id,
        )
    if context.user_id:
        return Origin(kind=OriginKind.USER, user_id=context.user_id)
    return _calling_integration(hass)


def _run(hass: HomeAssistant, context: Context, fired: datetime | None) -> Run | None:
    """Return the run of the automation or script that made a call in this context.

    The run Home Assistant's context variable of the running trace names, if it is in this context: followed (see
    `Runs`), with a stored trace, or an automation without `id` whose run holds this context. Else the latest run
    followed in the context: a script runs in the context of the automation that called it, and is followed until its
    last call has reached the listeners; the variable belongs to whoever fired the outer event when the call's event
    reached them late. Of a script still followed because it runs for another caller, a run whose stored trace ended
    before the call was fired did not make it. A call in a context of no run followed is found by the trace
    (`_traced_run`).
    """
    current = trace_id_get()
    runs = context_runs(hass, context.id)
    if (named := next((run for run in runs if (run.trace_key, run.run_id) == current), None)) is not None:
        return named
    # A run of this context that started before the journal, as one the variable names, is not followed.
    if (named := _named_run(hass, context, current)) is not None:
        return named
    if not runs:
        return _traced_run(hass, context, current)
    if run_context_id(untraced=True) == context.id:
        return _untraced_automation(runs) or runs[-1]
    return next((run for run in reversed(runs) if not _ended_before(hass, run, fired)), runs[-1])


def _ended_before(hass: HomeAssistant, run: Run, fired: datetime | None) -> bool:
    """Whether the stored trace of a run ended before this time."""
    if fired is None or run.trace_key is None or run.run_id is None:
        return False
    trace = _stored_trace(hass, run.trace_key, run.run_id)
    finish = trace.as_short_dict()["timestamp"].get("finish") if trace is not None else None
    return finish is not None and finish < fired


def _traced_run(hass: HomeAssistant, context: Context, current: tuple[str, str] | None) -> Run | None:
    """Return the run whose stored trace has this context, else the one the context variable of the running trace
    names; a trigger that does not fire sets that variable too.

    A call in a context of its own, as a legacy notify group's member calls and the bell's notifications, is the run
    of the variable: for an automation without `id`, which stores no trace, the automation its run's trace holds; its
    `automation_triggered` reaches the listeners only after its first calls when it started while an event was being
    dispatched.
    """
    traces = hass.data.get(DATA_TRACE) or {}
    found = [trace for bucket in traces.values() for trace in bucket.runs.values() if trace.context.id == context.id]
    if found:
        trace = max(found, key=_running_then_newest)
        return _of_trace(hass, trace.key, trace.run_id)
    if (
        current is not None
        and (bucket := traces.get(current[0])) is not None
        and current[1] not in bucket.not_triggered
    ):
        return _of_trace(hass, *current)
    return _untraced_run()


def _stored_trace(hass: HomeAssistant, key: str, run_id: str) -> BaseTrace | None:
    """The trace Home Assistant keeps of a run, by its key and run."""
    bucket = (hass.data.get(DATA_TRACE) or {}).get(key)
    return bucket.runs.get(run_id) if bucket is not None else None


def _untraced_run() -> Run | None:
    """The run of an automation without `id` this call is made in: the automation's state as the run started
    (`this`), which a trigger that does not fire leaves out."""
    this = untraced_variable("this")
    entity_id = this.get("entity_id") if isinstance(this, dict) else None
    if not isinstance(entity_id, str):
        return None
    return Run(kind=OriginKind.AUTOMATION, entity_id=entity_id, name=None, trace_key=None, run_id=None)


def _untraced_automation(runs: list[Run]) -> Run | None:
    """The automation without `id` among these runs; a script it ran in the same context may still be followed for a
    run of another automation."""
    return next((run for run in runs if run.kind is OriginKind.AUTOMATION and run.trace_key is None), None)


def _named_run(hass: HomeAssistant, context: Context, current: tuple[str, str] | None) -> Run | None:
    """The run the context variable of the running trace names, if its stored trace has this context."""
    if current is None:
        return None
    trace = _stored_trace(hass, *current)
    return _of_trace(hass, *current) if trace is not None and trace.context.id == context.id else None


def _of_trace(hass: HomeAssistant, key: str, run_id: str) -> Run | None:
    """The run of an automation's or script's trace, by its key and run."""
    domain, _, item_id = key.partition(".")
    if domain not in KINDS:
        return None
    entity_id = er.async_get(hass).async_get_entity_id(domain, domain, item_id)
    return Run(kind=KINDS[domain], entity_id=entity_id, name=item_id, trace_key=key, run_id=run_id)


def _running_then_newest(trace: BaseTrace) -> tuple[bool, datetime]:
    summary = trace.as_short_dict()
    return summary["state"] == "running", summary["timestamp"]["start"]


def _replayed_origin(origins: dict[str, Origin], context: Context) -> Origin:
    """Return the automation or script that ran in a recorded context with who started it, else the user, else
    an unknown origin; all marked as imported."""
    if (origin := origins.get(context.id)) is not None:
        return replace(origin, user_id=context.user_id)
    if context.user_id:
        return Origin(kind=OriginKind.USER, user_id=context.user_id, imported=True)
    return Origin(kind=OriginKind.UNKNOWN, imported=True)


def _calling_integration(hass: HomeAssistant) -> Origin:
    """Return the custom integration that made the call, Home Assistant for a built-in one, else unknown."""
    try:
        frame = get_integration_frame(exclude_integrations=NOT_CALLERS)
    except MissingIntegrationFrame:
        return Origin(kind=OriginKind.UNKNOWN)
    if not frame.custom_integration:
        return Origin(kind=OriginKind.SYSTEM)
    domain = frame.integration
    return Origin(kind=OriginKind.INTEGRATION, name=_integration_name(hass, domain) or domain, integration=domain)


def _integration_name(hass: HomeAssistant, domain: str) -> str | None:
    try:
        return async_get_loaded_integration(hass, domain).name
    except IntegrationNotLoaded:
        return None


def origin_key(origin: Origin) -> str:
    """Return what identifies an origin across notifications: its automation or script, its integration, else its kind.

    Stored as `origin_key`; the view by origin, the origin filter and the statistics group by it.
    """
    if origin.entity_id:
        return origin.entity_id
    if origin.integration:
        return f"{INTEGRATION_KEY_PREFIX}{origin.integration}"
    return origin.kind.value


class OriginNames:
    """The current names of origins while answering one request.

    Each origin is looked up once, however many notifications it sent, and only in memory: the state machine, the
    entity registry and the loaded integrations.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without any names."""
        self._hass = hass
        self._names: dict[str, str | None] = {}

    def name(self, key: str, stored: str | None) -> str | None:
        """Return the current name of the origin with this key, else the stored one; a kind has no name of its own."""
        if key in KIND_KEYS:
            return stored
        if key not in self._names:
            self._names[key] = self._lookup(key)
        return self._names[key] or stored

    def _lookup(self, key: str) -> str | None:
        if key.startswith(INTEGRATION_KEY_PREFIX):
            return _integration_name(self._hass, key.removeprefix(INTEGRATION_KEY_PREFIX))
        if state := self._hass.states.get(key):
            return state.name
        if entry := er.async_get(self._hass).async_get(key):
            return entry.name or entry.original_name
        return None
