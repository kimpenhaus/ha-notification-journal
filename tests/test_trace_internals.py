"""Home Assistant's trace internals that `origin._run` reads; a failure here means an update changed them."""

from datetime import datetime

from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

CHANGED = "Home Assistant changed the trace internals that origin._run reads"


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
