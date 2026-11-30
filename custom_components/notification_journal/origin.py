"""Find out what sent a notification."""

from __future__ import annotations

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

KINDS = {"automation": OriginKind.AUTOMATION, "script": OriginKind.SCRIPT}
KIND_KEYS = frozenset(kind.value for kind in OriginKind)
NOT_CALLERS = {DOMAIN, PN_DOMAIN}
"""Integrations on the stack that only pass a notification on: this one, and the bell reporting a change."""

replayed_origins: ContextVar[dict[str, Origin] | None] = ContextVar(
    "notification_journal_replayed_origins", default=None
)
"""Set while events from the recorder are replayed: the automations and scripts that ran, by context; the origin of
a replayed call comes from its recorded context instead of the trace and the call stack of the time."""


def resolve_origin(hass: HomeAssistant, context: Context) -> Origin:
    """Return the origin of a service call that is running right now.

    The automation or script that made the call is the run in its context (`_run`). Without one, the user of the
    context, else the integration on the call stack: the listeners of the call_service event usually run inside the
    call.
    """
    if (replayed := replayed_origins.get()) is not None:
        return _replayed_origin(replayed, context)
    if (run := _run(hass, context)) is not None:
        key, run_id = run
        domain, _, item_id = key.partition(".")
        if domain in KINDS:
            entity_id = er.async_get(hass).async_get_entity_id(domain, domain, item_id)
            state = hass.states.get(entity_id) if entity_id else None
            return Origin(
                kind=KINDS[domain],
                entity_id=entity_id,
                name=state.name if state else item_id,
                trace_key=key,
                run_id=run_id,
                user_id=context.user_id,
            )
    if context.user_id:
        return Origin(kind=OriginKind.USER, user_id=context.user_id)
    return _calling_integration(hass)


def _run(hass: HomeAssistant, context: Context) -> tuple[str, str] | None:
    """Return the trace key and run id of the automation or script whose run made a call in this context.

    Home Assistant keeps the running trace in a context variable, but an event fired while another one is being
    dispatched reaches its listeners afterwards, in the context of whoever fired the outer one, and a trigger that does
    not fire sets the variable too. A script runs in the context of the automation that called it; a call in a context
    of its own, as a legacy notify group's member calls, has no run to find.
    """
    traces = hass.data.get(DATA_TRACE) or {}
    current = trace_id_get()
    if current is not None and (bucket := traces.get(current[0])) is not None:
        trace = bucket.runs.get(current[1])
        if trace is not None and trace.context.id == context.id:
            return current
        if current[1] in bucket.not_triggered:
            current = None
    runs = [trace for bucket in traces.values() for trace in bucket.runs.values() if trace.context.id == context.id]
    if not runs:
        return current
    run = max(runs, key=_running_then_newest)
    return run.key, run.run_id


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
