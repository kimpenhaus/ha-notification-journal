"""The Companion app's error text that `timed_out` recognises; a failure here means an update reworded it."""

import json
from pathlib import Path

import homeassistant.components

from custom_components.notification_journal.models import timed_out

TEXTS = Path(homeassistant.components.__file__).parent / "mobile_app" / "translations" / "en.json"


def test_the_companion_apps_timeout_counts_as_timed_out() -> None:
    message = json.loads(TEXTS.read_text(encoding="utf-8"))["exceptions"]["timeout_sending_notification"]["message"]
    assert timed_out(message.replace("{device_name}", "Alex's phone")), f"Home Assistant reworded it: {message!r}"
