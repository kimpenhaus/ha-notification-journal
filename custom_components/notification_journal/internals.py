"""Check for what the journal reads of Home Assistant without an API, as an update may change it.

Nothing fails without it: notifications are recorded, but lose their origin, their members or their failures.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.translation import async_get_cached_translations

from .const import INTERNAL_NOTIFY, INTERNAL_PUSH_ERRORS, INTERNAL_TRACES
from .models import timed_out
from .recipients import (
    GROUP_MEMBER_KEYS,
    GROUP_PLATFORM,
    MOBILE_APP_DOMAIN,
    NOTIFY_DOMAIN,
    NOTIFY_SERVICES_KEY,
    legacy_services,
)

SERVICE_ATTRIBUTES: dict[str, dict[str, type]] = {
    GROUP_PLATFORM: {"_service_name": str, "entities": list},
    MOBILE_APP_DOMAIN: {"_service_name": str, "registered_targets": dict},
}
"""What `recipients` reads of the legacy notify services of these integrations."""


def _traces(hass: HomeAssistant) -> bool | None:
    """Whether `origin` and `traces` find the runs of automations and scripts."""
    if "trace" not in hass.config.components:
        return None
    kept = hass.data.get(DATA_TRACE)
    if not isinstance(kept, dict):
        return False
    runs = [(bucket, trace) for bucket in kept.values() for trace in bucket.runs.values()]
    return all(_readable(*run) for run in runs) if runs else None


def _readable(bucket: Any, trace: Any) -> bool:
    summary = trace.as_short_dict()
    texts = (trace.context.id, trace.key, trace.run_id, summary["state"])
    # A trace restored after a restart holds the time as text.
    return (
        hasattr(bucket, "not_triggered")
        and all(isinstance(text, str) for text in texts)
        and isinstance(summary["timestamp"]["start"], (datetime, str))
    )


def _notify_services(hass: HomeAssistant) -> bool | None:
    """Whether `recipients` finds the members of notify groups and the phones of the Companion app."""
    if NOTIFY_DOMAIN not in hass.config.components:
        return None
    services = legacy_services(hass)
    if services != hass.data.get(NOTIFY_SERVICES_KEY):
        return False
    read = [
        (service, attributes)
        for platform, attributes in SERVICE_ATTRIBUTES.items()
        for service in services.get(platform, ())
    ]
    if not read:
        return None
    return all(
        isinstance(getattr(service, attribute, None), kind)
        for service, attributes in read
        for attribute, kind in attributes.items()
    ) and all(
        isinstance(member, dict) and any(key in member for key in GROUP_MEMBER_KEYS)
        for group in services.get(GROUP_PLATFORM, ())
        for member in group.entities
    )


def _push_errors(hass: HomeAssistant) -> bool | None:
    """Whether the Companion app's timeout still begins as `models.timed_out` knows it, None without its texts."""
    if MOBILE_APP_DOMAIN not in hass.config.components:
        return None
    texts = async_get_cached_translations(hass, "en", "exceptions", MOBILE_APP_DOMAIN).values()
    return any(timed_out(text) for text in texts) if texts else None


CHECKS: dict[str, Callable[[HomeAssistant], bool | None]] = {
    INTERNAL_TRACES: _traces,
    INTERNAL_NOTIFY: _notify_services,
    INTERNAL_PUSH_ERRORS: _push_errors,
}


@callback
def check_internals(hass: HomeAssistant) -> dict[str, bool | None]:
    """Return for each internal whether it is as the journal reads it, None where nothing here uses it yet."""
    return {name: _holds(check, hass) for name, check in CHECKS.items()}


def _holds(check: Callable[[HomeAssistant], bool | None], hass: HomeAssistant) -> bool | None:
    try:
        return check(hass)
    except AttributeError, LookupError, TypeError:
        # Changed in a way the check did not expect.
        return False
