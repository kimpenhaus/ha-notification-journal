"""Follow the runs of automations and scripts by their context.

Home Assistant fires `automation_triggered` with the context of each run before the run's first call, also for an
automation without `id`, which stores no trace; a script runs in the context of its caller and fires `script_started`
with it. Those events carry the entity, its name and, where a trace is stored, its key and run. A call's context
therefore names the runs it can come from, however late its event reaches the listeners. The runs of an automation or
script are forgotten once none of them runs any more (its `current` attribute is 0): its state is written after a
run's last call, and events reach the listeners in the order they are fired.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID, ATTR_NAME
from homeassistant.core import CALLBACK_TYPE, Context, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.trace import trace_get, trace_id_get
from homeassistant.util.event_type import EventType
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .models import OriginKind

_LOGGER = logging.getLogger(__name__)

STARTED: dict[EventType[Any] | str, OriginKind] = {
    "automation_triggered": OriginKind.AUTOMATION,
    "script_started": OriginKind.SCRIPT,
}
"""The events Home Assistant fires in the context of a run as it starts, the kind of each."""
ATTR_ITEM_ID = "item_id"
ATTR_RUN_ID = "run_id"
ATTR_CURRENT = "current"
"""How many runs an automation or script has right now."""
MAX_CONTEXTS = 1000
"""Contexts kept at most; beyond them the oldest is forgotten, as for an automation that never stops running."""
MAX_RUNS_PER_CONTEXT = 100
"""Runs kept of one context at most, the automation and the latest scripts, as for a run that starts a script again
and again."""
UNTRACED_KEY = "automation.None"
"""The key Home Assistant gives the trace of an automation without `id`, which it does not store."""
RUNS: HassKey[Runs] = HassKey(f"{DOMAIN}_runs")


@dataclass(frozen=True, slots=True)
class Run:
    """A run of an automation or script, with its trace's key and run when Home Assistant stores one; its entity is
    unknown only for a trace whose entity has gone."""

    kind: OriginKind
    entity_id: str | None
    name: str | None
    trace_key: str | None
    run_id: str | None


class Runs:
    """The runs of automations and scripts that may still make calls, by context."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._by_context: dict[str, list[Run]] = {}
        self._by_entity: dict[str, set[str]] = {}
        self._tracking: dict[str, CALLBACK_TYPE] = {}

    def start(self) -> CALLBACK_TYPE:
        """Follow the runs; return how to stop."""
        stops = [self._hass.bus.async_listen(event_type, self._started) for event_type in STARTED]
        self._hass.data[RUNS] = self

        @callback
        def stop() -> None:
            for remove in [*stops, *self._tracking.values()]:
                remove()
            self._tracking.clear()
            self._hass.data.pop(RUNS, None)

        return stop

    def runs(self, context_id: str) -> list[Run]:
        """The runs in a context, the automation first and the scripts in the order they started."""
        return self._by_context.get(context_id, [])

    @callback
    def _started(self, event: Event) -> None:
        entity_id = event.data.get(ATTR_ENTITY_ID)
        if not isinstance(entity_id, str):
            return
        item_id, run_id = event.data.get(ATTR_ITEM_ID), event.data.get(ATTR_RUN_ID)
        domain = entity_id.partition(".")[0]
        traced = bool(item_id and run_id)
        run = Run(
            kind=STARTED[event.event_type],
            entity_id=entity_id,
            name=event.data.get(ATTR_NAME),
            trace_key=f"{domain}.{item_id}" if traced else None,
            run_id=run_id if traced else None,
        )
        context_id = event.context.id
        runs = self._by_context.setdefault(context_id, [])
        runs.append(run)
        if len(runs) > MAX_RUNS_PER_CONTEXT:
            del runs[1]
        self._by_entity.setdefault(entity_id, set()).add(context_id)
        if entity_id not in self._tracking:
            self._tracking[entity_id] = async_track_state_change_event(self._hass, entity_id, self._state_changed)
        if len(self._by_context) > MAX_CONTEXTS:
            oldest = next(iter(self._by_context))
            _LOGGER.debug("Following more than %s runs; forgetting the oldest", MAX_CONTEXTS)
            self._forget_context(oldest)

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is None or not state.attributes.get(ATTR_CURRENT):
            self._forget_entity(event.data["entity_id"])

    def _forget_entity(self, entity_id: str) -> None:
        for context_id in self._by_entity.pop(entity_id, set()):
            runs = [run for run in self._by_context.get(context_id, []) if run.entity_id != entity_id]
            if runs:
                self._by_context[context_id] = runs
            else:
                self._by_context.pop(context_id, None)
        if (untrack := self._tracking.pop(entity_id, None)) is not None:
            untrack()

    def _forget_context(self, context_id: str) -> None:
        for run in self._by_context.pop(context_id, []):
            if run.entity_id is not None and (contexts := self._by_entity.get(run.entity_id)) is not None:
                contexts.discard(context_id)
                if not contexts:
                    self._forget_entity(run.entity_id)


def context_runs(hass: HomeAssistant, context_id: str) -> list[Run]:
    """The runs followed in a context (see `Runs`), none while the journal does not follow them."""
    return runs.runs(context_id) if (runs := hass.data.get(RUNS)) is not None else []


def run_context_id(*, untraced: bool = False) -> str | None:
    """The context of the run of an automation or script this code runs in, `untraced` only of an automation without
    `id`, as its variables hold it."""
    context = untraced_variable("context") if untraced else run_variable("context")
    return context.id if isinstance(context, Context) else None


def untraced_variable(name: str) -> Any:
    """A variable of the run of an automation without `id` this code runs in (see `run_variable`), else None."""
    current = trace_id_get()
    return run_variable(name) if current is not None and current[0] == UNTRACED_KEY else None


def run_variable(name: str) -> Any:
    """A variable of the run of an automation or script this code runs in, from the trace Home Assistant builds for
    it, also where it does not store it, such as `context`, the run's context. The trace, not Home Assistant's copy of
    the variables, which the step's asyncio context keeps and the run's error is logged outside of."""
    for elements in (trace_get(clear=False) or {}).values():
        for element in elements:
            if (value := element.as_dict().get("changed_variables", {}).get(name)) is not None:
                return value
    return None
