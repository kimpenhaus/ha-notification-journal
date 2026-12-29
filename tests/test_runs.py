"""Tests of following the runs of automations and scripts by their context."""

import asyncio

import pytest
from homeassistant.core import Event, HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_capture_events

from custom_components.notification_journal import runs as runs_module
from custom_components.notification_journal.models import OriginKind
from custom_components.notification_journal.runs import RUNS, Run

from .home import async_setup_journal

WAITING = {
    "alias": "Waiting",
    "mode": "parallel",
    "triggers": {"trigger": "event", "event_type": "go"},
    "actions": [{"wait_for_trigger": {"trigger": "event", "event_type": "done"}}],
}
"""An automation without `id` whose runs wait for the event "done"."""


async def _start(hass: HomeAssistant, times: int) -> list[str]:
    """Start the automation's runs; return their contexts."""
    started: list[Event] = async_capture_events(hass, "automation_triggered")
    assert await async_setup_component(hass, "automation", {"automation": [WAITING]})
    await hass.async_block_till_done()
    for _ in range(times):
        hass.bus.async_fire("go")
        await _turns()
    return [event.context.id for event in started]


async def _turns() -> None:
    """Let the event loop run the runs up to their wait; waiting for all tasks would wait for the runs to end."""
    for _ in range(10):
        await asyncio.sleep(0)


async def _finish(hass: HomeAssistant) -> None:
    hass.bus.async_fire("done")
    await hass.async_block_till_done()


async def test_a_run_is_followed_until_none_of_its_automation_runs(hass: HomeAssistant) -> None:
    await async_setup_journal(hass)
    (context,) = await _start(hass, 1)

    followed = hass.data[RUNS].runs(context)
    await _finish(hass)

    assert followed == [Run(OriginKind.AUTOMATION, "automation.waiting", "Waiting", None, None)]
    assert hass.data[RUNS].runs(context) == []


async def test_beyond_the_limit_the_oldest_run_is_forgotten(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs_module, "MAX_CONTEXTS", 2)
    await async_setup_journal(hass)

    first, *others = await _start(hass, 3)
    followed = [hass.data[RUNS].runs(context) for context in (first, *others)]
    await _finish(hass)

    assert followed[0] == []
    assert all(followed[1:])
