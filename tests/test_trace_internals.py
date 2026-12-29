"""Home Assistant's trace internals that `origin`, `runs` and `traces` read; a failure here means an update changed
them."""

import logging
from datetime import datetime

from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.trace import trace_get
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_capture_events

from custom_components.notification_journal.runs import untraced_variable
from custom_components.notification_journal.traces import AUTOMATION_LOGGER

CHANGED = "Home Assistant changed the trace internals that origin, runs or traces read"


async def test_kept_runs_carry_what_origin_reads(hass: HomeAssistant) -> None:
    assert await async_setup_component(
        hass,
        "automation",
        {"automation": {"id": "ping", "triggers": {"trigger": "event", "event_type": "ping"}, "actions": []}},
    )
    await hass.async_block_till_done()

    hass.bus.async_fire("ping")
    await hass.async_block_till_done()

    assert DATA_TRACE in hass.data, CHANGED
    bucket = hass.data[DATA_TRACE].get("automation.ping")
    assert bucket is not None, CHANGED
    assert hasattr(bucket, "runs") and hasattr(bucket, "not_triggered"), CHANGED
    assert len(bucket.runs) == 1, CHANGED
    (run_id, trace), *_ = bucket.runs.items()
    assert (trace.key, trace.run_id) == ("automation.ping", run_id), CHANGED
    assert isinstance(trace.context.id, str), CHANGED
    assert run_id not in bucket.not_triggered, CHANGED
    summary = trace.as_short_dict()
    assert summary.get("state") in ("running", "stopped"), CHANGED
    assert isinstance(summary.get("timestamp", {}).get("start"), datetime), CHANGED


async def test_a_run_without_id_carries_what_runs_and_the_failure_log_read(hass: HomeAssistant) -> None:
    """`runs.Runs` follows `automation_triggered`; `origin` reads `this` and `context`, and `traces._RunFailedLog` the
    failed step and `context`, from the trace of a run without `id`, in the asyncio context of its error's log line."""
    hass.services.async_register("notify", "broken", _raise)
    triggered: list[Event] = async_capture_events(hass, "automation_triggered")
    logged: list[tuple[str, object, object, list]] = []

    class Handler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            steps = [
                element.as_dict()
                for elements in (trace_get(clear=False) or {}).values()
                for element in elements
                if element.as_dict().get("error")
            ]
            logged.append((record.getMessage(), untraced_variable("context"), untraced_variable("this"), steps))

    handler = Handler(logging.ERROR)
    logging.getLogger(AUTOMATION_LOGGER).addHandler(handler)
    try:
        assert await async_setup_component(
            hass,
            "automation",
            {
                "automation": {
                    "alias": "Ping",
                    "triggers": {"trigger": "event", "event_type": "ping"},
                    "actions": [{"action": "notify.broken", "data": {"message": "Lost"}}],
                }
            },
        )
        await hass.async_block_till_done()
        hass.bus.async_fire("ping")
        await hass.async_block_till_done()
    finally:
        logging.getLogger(AUTOMATION_LOGGER).removeHandler(handler)

    (event,) = triggered
    assert (event.data.get("entity_id"), event.data.get("name")) == ("automation.ping", "Ping"), CHANGED
    assert "automation.None" not in hass.data.get(DATA_TRACE, {}), CHANGED
    (_message, context, this, steps), *_ = [entry for entry in logged if entry[3]]
    assert isinstance(context, Context) and context.id == event.context.id, CHANGED
    assert isinstance(this, dict) and this.get("entity_id") == "automation.ping", CHANGED
    (step,) = steps
    assert step["result"]["params"]["service_data"]["message"] == "Lost", CHANGED


async def _raise(call: ServiceCall) -> None:
    raise HomeAssistantError("Down")
