"""Tests of the secrets hidden in the panel: what is found, and where it stays shown."""

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_capture_events
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.notification_journal import hidden
from custom_components.notification_journal.const import (
    CONF_HIDDEN_TEXTS,
    CONF_HIDE_SECRETS,
    DEFAULT_OPTIONS,
    DOMAIN,
    EVENT_RECORDED,
    SERVICE_QUERY,
    SIGNAL_CHANGED,
)
from custom_components.notification_journal.hidden import HiddenTexts, compile_text, load_hidden_texts
from custom_components.notification_journal.models import Answer, Call, NotificationRecord, Origin, OriginKind
from custom_components.notification_journal.today import TodayCounts

SECRETS = """
door_code: 4711
garage: 0815
gate: 0471
date: 2024-05-17
wifi: "pa$$ wörd!"
long: blue-4711-fox
short: 123
on: true
own: http://home.example:8123
host: home.example
port: 8123
webhook: https://chat.example/hooks/T0/B0
camera: http://192.0.2.7
server: 192.0.2.8
token: ab/cd+ef==
door: http://:1234@192.0.2.7
list: [door-list]
stream: rtsp://192.0.2.7
key: 192.0.2.7/key-abc
"""


def _load(tmp_path: Path, secrets: str | None = SECRETS, texts: tuple[str, ...] = ()) -> HiddenTexts:
    file = tmp_path / "secrets.yaml"
    if secrets is not None:
        file.write_text(secrets, encoding="utf-8")
    return load_hidden_texts(texts, str(file), ["http://home.example:8123"])


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Code: 4711.", "Code: ••••."),
        ("**4711** and _4711_", "**••••** and _••••_"),
        ("blue-4711-fox", "••••"),
        ("0815 or 0471 since 2024-05-17", "•••• or •••• since ••••"),
        ("14711, 47110 and x4711", "14711, 47110 and x4711"),
        ("Wi-Fi: pa$$ wörd!", "Wi-Fi: ••••"),
        ("123 is short, true is common", "123 is short, true is common"),
        ("http://home.example/local/a.jpg", "http://home.example/local/a.jpg"),
        ("http://192.0.2.7/a.jpg from 192.0.2.8", "http://192.0.2.7/a.jpg from 192.0.2.8"),
        ("https://chat.example/hooks/T0/B0", "••••"),
        ("http://alex:pa%24%24%20w%C3%B6rd%21@192.0.2.7", "http://alex:••••@192.0.2.7"),
        ("q=pa%24%24+w%c3%b6rd!", "q=••••"),
        ("sms:?body=Code%204711%2C%20now", "sms:?body=Code%20••••%2C%20now"),
        ("t=ab/cd%2Bef%3D%3D or t=ab%2Fcd%2bef==", "t=•••• or t=••••"),
        ("http://home.example:8123/local/a.jpg", "http://home.example:8123/local/a.jpg"),
        ("http://:1234@192.0.2.7", "••••"),
        ("rtsp://192.0.2.7/key-abc", "••••"),
        ("http://alex:4711@192.0.2.7/a.jpg", "http://alex:••••@192.0.2.7/a.jpg"),
    ],
)
def test_the_values_in_secrets_yaml_are_hidden(tmp_path: Path, text: str, shown: str) -> None:
    assert _load(tmp_path).hide(text) == shown


def test_data_is_hidden_at_any_depth_but_what_the_panel_looks_up(tmp_path: Path) -> None:
    data = {"code": 4711, "4711": True, "none": None, "data": {"tag": "4711", "list": ["4711", 1.5]}}

    assert _load(tmp_path).hide(data) == {
        "code": "••••",
        "4711": True,
        "none": None,
        "data": {"tag": "4711", "list": ["••••", 1.5]},
    }


@pytest.mark.parametrize(
    ("option", "text", "shown"),
    [
        ("garage", "The Garage, not the garages", "The ••••, not the garages"),
        (r"\d{6}", "Your code is 123456, not 1234567", "Your code is ••••, not 1234567"),
        (r"code(?: is)?:? (\d+)(?: or (\d+))?", "Code: 12 or 345, room 12", "Code: •••• or ••••, room 12"),
        (r"code (\d+)?", "code - 12", "code - 12"),
        (r"code(?=: (\d+))", "code: 12", "code: ••••"),
        ("pa$$word", "My Pa$$word!", "My ••••!"),
        ("1+1=2", "1+1=2 or 11=2", "•••• or ••••"),
    ],
)
def test_the_texts_of_the_options_are_hidden(tmp_path: Path, option: str, text: str, shown: str) -> None:
    assert _load(tmp_path, texts=(option,)).hide(text) == shown


def test_overlapping_texts_are_hidden_as_one(tmp_path: Path) -> None:
    hidden = _load(tmp_path, texts=(r"\d{4}", "garage", "garage-secret-9", r"pin (\S+) (\d+)"))

    assert hidden.hide("blue-4711-fox, garage-secret-9, pin 4711 12") == "••••, ••••, pin •••• ••••"


@pytest.mark.parametrize("text", ["(", "a*", "a{99999999999999999999}"])
def test_an_unusable_text_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        compile_text(text)


def test_secrets_stay_shown_when_turned_off_or_missing(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert _load(tmp_path, None).hide("4711") == "4711"
    assert _load(tmp_path, "- [").hide("4711") == "4711"
    assert "does not hide its values" in caplog.text
    assert _load(tmp_path).hide("4711") == "••••"
    assert load_hidden_texts((), None, ()).hide("4711") == "4711"


def test_a_tab_in_secrets_yaml_is_read_as_home_assistant_does(tmp_path: Path) -> None:
    assert _load(tmp_path, "wifi:\thunter2").hide("hunter2") == "••••"


def test_a_secret_is_never_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with patch(f"{hidden.__name__}.load_yaml", side_effect=HomeAssistantError("undefined alias hunter2")):
        assert _load(tmp_path, "wifi: hunter2").hide("hunter2") == "hunter2"

    assert "does not hide its values" in caplog.text
    assert "hunter2" not in caplog.text


async def _call(client: Any, **msg: Any) -> Any:
    await client.send_json_auto_id(msg)
    return (await client.receive_json())["result"]


async def test_the_panel_gets_hidden_texts_only_when_it_asks(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    options = {**DEFAULT_OPTIONS, CONF_HIDDEN_TEXTS: ["4711"], CONF_HIDE_SECRETS: False}
    entry = MockConfigEntry(domain=DOMAIN, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    store = entry.runtime_data.store
    events = async_capture_events(hass, EVENT_RECORDED)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]

    def record(record_id: str, message: str, **changes: Any) -> NotificationRecord:
        return NotificationRecord(
            id=record_id,
            time=dt_util.utcnow(),
            source="notify",
            channel="notify.family",
            title=changes.pop("title", None),
            message=message,
            data=changes.pop("data", None),
            recipients=[],
            origin=Origin(kind=OriginKind.UNKNOWN),
            context_id=record_id,
            **changes,
        )

    secret = record(
        "secret",
        "Code 4711",
        title="4711",
        data={"data": {"tag": "door", "note": "4711"}},
        error="4711 failed",
        inner_calls=[Call("notify.phone", [], "c1", error="No 4711")],
        answers=[Answer("OK", dt_util.utcnow(), reply_text="Thanks, 4711")],
    )
    store.add(secret)
    store.add(record("plain", "Dinner", replaces=["secret"], data={"data": {"tag": "door"}}))
    await store.async_flush()
    await hass.async_block_till_done(wait_background_tasks=True)

    def texts(shown: dict[str, Any]) -> list[Any]:
        return [
            shown["title"],
            shown["message"],
            shown["data"]["data"]["note"],
            shown["error"],
            shown["inner_calls"][0]["error"],
            shown["answers"][0]["reply_text"],
        ]

    masked = ["••••", "Code ••••", "••••", "•••• failed", "No ••••", "Thanks, ••••"]
    pushed = {event["id"]: event for event in [(await client.receive_json())["event"]["record"] for _ in range(2)]}
    assert texts(pushed["secret"]) == masked
    listed = {shown["id"]: shown for shown in (await _call(client, type=f"{DOMAIN}/list"))["records"]}
    assert texts(listed["secret"]) == masked
    assert (listed["secret"]["hidden"], listed["plain"]["hidden"]) == (True, False)
    (link,) = listed["plain"]["links"]["replaces"]
    assert (link["id"], link["title"], link["message"]) == ("secret", "••••", "Code ••••")
    got = await _call(client, type=f"{DOMAIN}/get", record_id="secret")
    assert (texts(got), got["hidden"]) == (masked, True)

    revealed = await _call(client, type=f"{DOMAIN}/get", record_id="secret", reveal=True)

    plain = ["4711", "Code 4711", "4711", "4711 failed", "No 4711", "Thanks, 4711"]
    assert texts(revealed) == [text.replace("4711", "\ue0004711\ue001") for text in plain]
    assert revealed["hidden"]
    # Automations get the texts as they are.
    assert {event.data["message"] for event in events} == {"Code 4711", "Dinner"}
    queried = await hass.services.async_call(
        DOMAIN, SERVICE_QUERY, {"text": "4711"}, blocking=True, return_response=True
    )
    assert [texts(shown) for shown in queried["records"]] == [plain]

    # An open panel stays subscribed while the entry reloads.
    assert await hass.config_entries.async_unload(entry.entry_id)
    async_dispatcher_send(hass, SIGNAL_CHANGED, "updated", secret.id, secret)
    assert texts((await client.receive_json())["event"]["record"]) == masked

    # It loads its list again after the reload, as other texts may be hidden, also when a first try fails.
    assert hass.config_entries.async_update_entry(entry, options={**options, CONF_HIDDEN_TEXTS: ["Dinner"]})
    with patch(
        f"{TodayCounts.__module__}.TodayCounts.async_config_entry_first_refresh", side_effect=ConfigEntryNotReady
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert (await client.receive_json())["event"]["change"] == "reload"
    listed = {shown["id"]: shown for shown in (await _call(client, type=f"{DOMAIN}/list"))["records"]}
    assert (listed["secret"]["message"], listed["plain"]["message"]) == ("Code 4711", "••••")
