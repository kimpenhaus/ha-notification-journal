"""Runs every example of docs/how-it-records.md, checking each of its rows; how they are kept: AGENTS.md."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import Context, HomeAssistant, ServiceCall

from custom_components.notification_journal.failures import MOBILE_APP_LOGGER
from custom_components.notification_journal.models import DEVICE_RANK, Call, NotificationRecord, RecipientKind, Status

from .home import (
    CHATS,
    FAILED,
    PHONES,
    TAG,
    TIMEOUT,
    async_action,
    async_records,
    async_run_automation,
    async_setup_home,
    async_setup_journal,
    device_name,
    ending,
    recipient_name,
    setup_speakers_and_chats,
)

ROOT = Path(__file__).parent.parent
DOC = ROOT / "docs" / "how-it-records.md"
NONE = "\N{EN DASH}"
NOT_RECORDED = "not recorded"
DESCRIBING = ("Reaches", "Alex's phone shows", "Sam's phone shows")
CARD = ("Channel", "Under the group", "Recipients", "Status")
SPOKEN_CARD = ("Channel", "Recipients", "Status")
"""The card of a spoken announcement or Telegram message, which has no group."""
CARDS = (CARD, SPOKEN_CARD)
NOTIFICATIONS = tuple(f"{nth} notification" for nth in ("First", "Second", "Third"))
"""The columns of a tag table, from the first to the last notification of its examples."""
PANEL_TEXTS = json.loads((ROOT / "frontend" / "src" / "translations" / "en.json").read_text(encoding="utf-8"))
Step = Callable[[HomeAssistant], Awaitable[None]]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


@dataclass
class Example:
    """An example of the page: named by its calls, with what the notifications it records show after each row."""

    name: str
    tags: bool
    after: list[list[tuple[str, ...]]]


def _notifications(columns: list[str]) -> tuple[str, ...]:
    """The columns of a tag table's notifications, the first ones of `NOTIFICATIONS` it ends with; none for another
    table."""
    return next(
        (NOTIFICATIONS[:n] for n in range(len(NOTIFICATIONS), 1, -1) if tuple(columns[-n:]) == NOTIFICATIONS[:n]), ()
    )


def _examples() -> list[Example]:
    """The examples of the page's tables. A table is an example table by its last columns: `CARD` or `SPOKEN_CARD`,
    one row a call and its notification, or the first of `NOTIFICATIONS`, one row a call and what every notification
    of the example shows after it. A row starting with `then` is a later call of the example above; the other columns,
    apart from `DESCRIBING`, name the example."""
    examples: list[Example] = []
    columns: list[str] | None = None
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            columns = None
        elif columns is None:
            columns = _cells(line)
            results = next((card for card in CARDS if tuple(columns[-len(card) :]) == card), _notifications(columns))
            if not results:
                assert not {*CARD[:3], *NOTIFICATIONS} & {*columns}, f"an example table this test does not read: {line}"
                columns = []
        elif columns and not line.startswith("|-"):
            row = dict(zip(columns, _cells(line), strict=True))
            tags = results not in CARDS
            name = " \N{MIDDLE DOT} ".join(
                row[column] for column in columns[: -len(results)] if column not in DESCRIBING
            )
            if tags:
                shown = [(row[column],) for column in results if row[column] not in (NONE, NOT_RECORDED)]
            else:
                shown = [] if row["Channel"] == NOT_RECORDED else [tuple(row.get(column, NONE) for column in CARD)]
            if name.startswith("then "):
                earlier = examples.pop()
                if not tags:
                    shown = [*earlier.after[-1], *shown]
                examples.append(Example(f"{earlier.name} / {name}", tags, [*earlier.after, shown]))
            else:
                examples.append(Example(name, tags, [shown]))
    return examples


EXAMPLES = _examples()
DOCUMENTED = {example.name: example for example in EXAMPLES}


class Case:
    """The calls made one after the other, one for each row of the example; the notify entities unavailable before,
    the channels skipped, the phones that fail with the error they log, and the decision on issue #230 to fix it when
    the journal does not meet the example yet."""

    def __init__(
        self,
        *steps: Step,
        unavailable: Sequence[str] = (),
        skipped: Sequence[str] = (),
        failing: dict[str, str | list[str | None]] | None = None,
        deviation: str | None = None,
    ) -> None:
        self.steps = steps
        self.unavailable = unavailable
        self.skipped = list(skipped)
        self.failing = failing or {}
        self.deviation = deviation


def _action(service: str, **data: Any) -> Step:
    return partial(async_action, action=f"notify.{service}", **data)


def _send_message(
    *entity_ids: str,
    area: str | None = None,
    exclude: Sequence[str] = (),
    automation: bool = False,
    with_id: bool = True,
) -> Step:
    """notify.send_message; in an automation, `with_id` or without `id`, for an error a notify entity raises, which
    only its run holds."""
    target: dict[str, Any] = {}
    if entity_ids:
        target["entity_id"] = list(entity_ids)
    if area:
        target["area"] = area
    if exclude:
        target["exclude"] = {"entity_id": list(exclude)}
    if automation:

        async def run(hass: HomeAssistant) -> None:
            await async_run_automation(hass, ("notify.send_message", target), with_id=with_id)

        return run
    return partial(async_action, action="notify.send_message", **target)


def _speak(*players: str) -> Step:
    return partial(async_action, action="tts.speak", entity_id="tts.home", media_player_entity_id=list(players))


def _announce(*satellites: str, area: str | None = None) -> Step:
    target = {"area": area} if area else {"entity_id": list(satellites)}
    return partial(async_action, action="assist_satellite.announce", **target)


def _telegram(*chats: str, by_id: bool = False) -> Step:
    target = {"chat_id": [CHATS[chat][1] for chat in chats]} if by_id else {"entity_id": list(chats)}
    return partial(async_action, action="telegram_bot.send_message", **target)


def _with_button(service: str, message: str = "Dinner", **data: Any) -> Step:
    """A call with a button, the same one in each."""
    return _action(service, message=message, data={"actions": [{"action": "DONE", "title": "Done"}], **data})


def _alex_taps(**sent: str) -> Step:
    """Alex taps the button of `_with_button`; `sent` is what the phone sends back of the notification."""

    async def run(hass: HomeAssistant) -> None:
        user_id = hass.states.get("person.alex").attributes["user_id"]
        data = {"action": "DONE", **sent}
        hass.bus.async_fire("mobile_app_notification_action", data, context=Context(user_id=user_id))
        await hass.async_block_till_done()

    return run


def _tapped(service: str) -> Step:
    """A call with a button, which Alex taps afterwards."""

    async def run(hass: HomeAssistant) -> None:
        await _with_button(service)(hass)
        await _alex_taps()(hass)

    return run


def _failing_later(service: str, action: str | None = None, **data: Any) -> tuple[Step, Step]:
    """A call to a phone, or `action` reaching it, whose push there fails, and the report of its error, which the
    Companion app logs in the call's asyncio context once its push server answers: after the later calls made in
    between, which arrive."""
    pending: list[tuple[asyncio.Event, asyncio.Task]] = []

    async def call(hass: HomeAssistant) -> None:
        pending.clear()
        arrives = hass.services.async_services_for_domain("notify")[service]
        sending, reported = asyncio.Event(), asyncio.Event()

        async def send(_call: ServiceCall) -> None:
            sending.set()
            await reported.wait()
            logging.getLogger(MOBILE_APP_LOGGER).error(FAILED.format(PHONES[f"notify.{service}"]))

        hass.services.async_register("notify", service, send)
        made = asyncio.create_task(async_action(hass, f"notify.{action or service}", **data))
        pending.append((reported, made))
        await asyncio.wait_for(sending.wait(), 5)
        hass.services.async_register("notify", service, arrives.job.target, arrives.schema, arrives.supports_response)
        await hass.async_block_till_done()

    async def report(hass: HomeAssistant) -> None:
        reported, made = pending.pop()
        reported.set()
        await made

    return call, report


ALEXS_PHONE, SAMS_PHONE = "notify.mobile_app_alex", "notify.mobile_app_sam"

OPEN, CLOSED = {"message": "Door open", **TAG}, {"message": "Door closed", **TAG}
LOCKED = {"message": "Door locked", **TAG}
SPOKEN = {"message": "TTS", **TAG}
ALEX_FAILING_LATER, ALEX_REPORTED = _failing_later("mobile_app_alex", **CLOSED)
SAM_FAILING_LATER, SAM_REPORTED = _failing_later("mobile_app_sam", "family", **CLOSED)
CLEAR = {"message": "clear_notification", **TAG}
CASES = {
    # Recipients
    "`notify.mobile_app_alex`": Case(_action("mobile_app_alex")),
    "`notify.send_message` to `notify.tv`": Case(_send_message("notify.tv")),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv")
    ),
    "`notify.send_message` to `notify.alex_phone` and `notify.sam_phone`": Case(
        _send_message("notify.alex_phone", "notify.sam_phone")
    ),
    "`notify.send_message` to the area *Downstairs*, `exclude` `notify.tv`": Case(
        _send_message(area="Downstairs", exclude=["notify.tv"])
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable": Case(
        _send_message("notify.kitchen_display", "notify.tv"), unavailable=["notify.tv"]
    ),
    "`notify.send_message` to `notify.tv`, the TV unavailable": Case(
        _send_message("notify.tv"), unavailable=["notify.tv"]
    ),
    "`notify.send_message` to the area *Downstairs*, the TV unavailable": Case(
        _send_message(area="Downstairs"), unavailable=["notify.tv"]
    ),
    # Groups
    "`notify.family`": Case(_action("family")),
    "`notify.house`": Case(_action("house")),
    "`notify.notify`": Case(_action("notify")),
    "`notify.notify` with `target` Sam's phone": Case(_action("notify", target=["webhook-sam"])),
    "`notify.everyone`": Case(_action("everyone")),
    "`notify.send_message` to `notify.displays`": Case(_send_message("notify.displays")),
    "`notify.send_message` to `notify.displays` and `notify.tv`": Case(_send_message("notify.displays", "notify.tv")),
    (
        "`notify.family` with the text *Dinner*, each call a notification of its own"
        " / then `notify.mobile_app_alex` with the same text"
    ): Case(_action("family"), _action("mobile_app_alex")),
    # Skipped channels
    "`notify.family` · Sam's phone": Case(_action("family"), skipped=[SAMS_PHONE]),
    "`notify.family` · both phones": Case(_action("family"), skipped=[ALEXS_PHONE, SAMS_PHONE]),
    "`notify.family` · the group": Case(_action("family"), skipped=["notify.family"]),
    "`notify.house` · Sam's phone, so `notify.kids` reaches no one left": Case(_action("house"), skipped=[SAMS_PHONE]),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · `notify.tv`": Case(
        _send_message("notify.kitchen_display", "notify.tv"), skipped=["notify.tv"]
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable · the kitchen display": Case(
        _send_message("notify.kitchen_display", "notify.tv"),
        skipped=["notify.kitchen_display"],
        unavailable=["notify.tv"],
    ),
    # Failures
    "`notify.mobile_app_sam` · an error": Case(_action("mobile_app_sam"), failing={SAMS_PHONE: FAILED}),
    "`notify.family` · an error for Sam's phone": Case(_action("family"), failing={SAMS_PHONE: FAILED}),
    "`notify.family` · an error for both phones": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: FAILED}
    ),
    "`notify.notify` · an error for Sam's phone": Case(_action("notify"), failing={SAMS_PHONE: FAILED}),
    "`notify.everyone` · an error for Sam's phone": Case(_action("everyone"), failing={SAMS_PHONE: FAILED}),
    "`notify.house` · an error for Sam's phone through `notify.kids`": Case(
        _action("house"), failing={SAMS_PHONE: [None, FAILED]}
    ),
    "`notify.family` · a timeout for Sam's phone": Case(_action("family"), failing={SAMS_PHONE: TIMEOUT}),
    "`notify.family` · a timeout for both phones": Case(
        _action("family"), failing={ALEXS_PHONE: TIMEOUT, SAMS_PHONE: TIMEOUT}
    ),
    "`notify.family` · an error for Alex's phone, a timeout for Sam's": Case(
        _action("family"), failing={ALEXS_PHONE: FAILED, SAMS_PHONE: TIMEOUT}
    ),
    "`notify.send_message` to `notify.sam_phone` · a timeout": Case(
        _send_message("notify.sam_phone", automation=True), failing={"notify.sam_phone": TIMEOUT}
    ),
    "`notify.send_message` to `notify.sam_phone` in an automation without `id` · an error": Case(
        _send_message("notify.sam_phone", automation=True, with_id=False), failing={"notify.sam_phone": FAILED}
    ),
    "`notify.send_message` to `notify.alex_phone` and `notify.sam_phone` · a timeout for Sam's phone": Case(
        _send_message("notify.alex_phone", "notify.sam_phone", automation=True),
        failing={"notify.sam_phone": TIMEOUT},
    ),
    "`notify.send_message` to `notify.kitchen_display` and `notify.tv` · an error for the TV": Case(
        _send_message("notify.kitchen_display", "notify.tv", automation=True), failing={"notify.tv": FAILED}
    ),
    "`notify.send_message` to `notify.displays` · an error for the kitchen display": Case(
        _send_message("notify.displays", automation=True),
        failing={"notify.kitchen_display": FAILED},
    ),
    "`notify.send_message` to `notify.displays` · the kitchen display unavailable": Case(
        _send_message("notify.displays"), unavailable=["notify.kitchen_display"]
    ),
    # Answers
    "`notify.mobile_app_alex` · Alex taps the button": Case(_tapped("mobile_app_alex")),
    "`notify.family` · Alex taps the button": Case(_tapped("family")),
    "`notify.family` · a timeout for Alex's phone, Alex taps the button": Case(
        _tapped("family"), failing={ALEXS_PHONE: TIMEOUT}
    ),
    "`notify.family` · an error for Alex's phone, Alex taps the button": Case(
        _tapped("family"), failing={ALEXS_PHONE: FAILED}
    ),
    "`notify.family` · an error for Sam's phone, Alex taps the button": Case(
        _tapped("family"), failing={SAMS_PHONE: FAILED}
    ),
    "`notify.family` · a timeout for Sam's phone, Alex taps the button": Case(
        _tapped("family"), failing={SAMS_PHONE: TIMEOUT}
    ),
    "`notify.notify` · an error for Sam's phone, Alex taps the button": Case(
        _tapped("notify"), failing={SAMS_PHONE: FAILED}
    ),
    # Spoken announcements and Telegram
    "`tts.speak` on `media_player.kitchen` and `media_player.living_room` · the living room": Case(
        _speak("media_player.kitchen", "media_player.living_room"), skipped=["media_player.living_room"]
    ),
    "`tts.speak` on `media_player.downstairs` · the living room": Case(
        _speak("media_player.downstairs"), skipped=["media_player.living_room"]
    ),
    "`tts.speak` on `media_player.downstairs` · the group": Case(
        _speak("media_player.downstairs"), skipped=["media_player.downstairs"]
    ),
    "`tts.speak` on `media_player.kitchen` · the kitchen": Case(
        _speak("media_player.kitchen"), skipped=["media_player.kitchen"]
    ),
    "`assist_satellite.announce` on `assist_satellite.hall` and `assist_satellite.office` · the office": Case(
        _announce("assist_satellite.hall", "assist_satellite.office"), skipped=["assist_satellite.office"]
    ),
    "`assist_satellite.announce` on the area *Upstairs* · the office": Case(
        _announce(area="Upstairs"), skipped=["assist_satellite.office"]
    ),
    "`telegram_bot.send_message` to `notify.telegram_alex` and `notify.telegram_sam` · Sam's chat": Case(
        _telegram("notify.telegram_alex", "notify.telegram_sam"), skipped=["notify.telegram_sam"]
    ),
    "`telegram_bot.send_message` to the chat IDs of Alex and Sam · Sam's chat": Case(
        _telegram("notify.telegram_alex", "notify.telegram_sam", by_id=True), skipped=["notify.telegram_sam"]
    ),
    "`telegram_bot.send_message` to `notify.telegram_sam` · Sam's chat": Case(
        _telegram("notify.telegram_sam"), skipped=["notify.telegram_sam"]
    ),
    # Tags
    "`notify.family` with *Door open* / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("family", **OPEN), _action("mobile_app_alex", **CLOSED)
    ),
    "`notify.family` with *Door open* / then `notify.family` with *Door closed*": Case(
        _action("family", **OPEN), _action("family", **CLOSED)
    ),
    "`notify.notify` with *Door open* / then `notify.family` with *Door closed*": Case(
        _action("notify", **OPEN), _action("family", **CLOSED)
    ),
    "`notify.family` with *Door open*, Sam's phone skipped / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("family", **OPEN), _action("mobile_app_alex", **CLOSED), skipped=[SAMS_PHONE]
    ),
    "`notify.mobile_app_sam` with *Door open*, `notify.kids` skipped / then `notify.kids` with *Door closed*": Case(
        _action("mobile_app_sam", **OPEN), _action("kids", **CLOSED), skipped=["notify.kids"]
    ),
    "`notify.family` with *Door open* / then `notify.family` with *Door closed*, an error for Sam's phone / then"
    " `clear_notification` through `notify.mobile_app_sam`": Case(
        _action("family", **OPEN),
        _action("family", **CLOSED),
        _action("mobile_app_sam", **CLEAR),
        failing={SAMS_PHONE: [None, FAILED]},
    ),
    "`notify.family` with *Door open*, an error for Sam's phone / then `notify.family` with *Door closed*": Case(
        _action("family", **OPEN), _action("family", **CLOSED), failing={SAMS_PHONE: [FAILED]}
    ),
    "`notify.family` with *Door open*, a timeout for Sam's phone / then `notify.mobile_app_sam` with"
    " *Door closed*": Case(
        _action("family", **OPEN),
        _action("mobile_app_sam", **CLOSED),
        failing={SAMS_PHONE: [TIMEOUT]},
    ),
    "`notify.staff` with *Door open* / then `notify.mobile_app_alex` with *Door closed*": Case(
        _action("staff", **OPEN), _action("mobile_app_alex", **CLOSED)
    ),
    "`notify.family` with *Door open* / then `notify.mobile_app_alex` with *Door closed* / then `clear_notification`"
    " through `notify.mobile_app_sam`": Case(
        _action("family", **OPEN),
        _action("mobile_app_alex", **CLOSED),
        _action("mobile_app_sam", **CLEAR),
    ),
    "`notify.family` with *Door open* / then `clear_notification` through `notify.notify`": Case(
        _action("family", **OPEN), _action("notify", **CLEAR)
    ),
    "`notify.mobile_app_alex` with *Door open* / then `clear_notification` through `notify.mobile_app_alex` / then"
    " `notify.mobile_app_alex` with *Door open*": Case(
        _action("mobile_app_alex", **OPEN), _action("mobile_app_alex", **CLEAR), _action("mobile_app_alex", **OPEN)
    ),
    "`notify.family` with *Door open* / then `clear_notification` through `notify.staff`": Case(
        _action("family", **OPEN), _action("staff", **CLEAR)
    ),
    "`clear_notification` through `notify.family`, nothing sent before": Case(_action("family", **CLEAR)),
    **{
        "`notify.mobile_app_alex` with *Door open* / then `notify.mobile_app_alex` with *Door closed*, its error"
        f" reported later / then {then} / then the error of *Door closed* is reported": Case(
            _action("mobile_app_alex", **OPEN), ALEX_FAILING_LATER, _action("mobile_app_alex", **data), ALEX_REPORTED
        )
        for then, data in (
            ("`notify.mobile_app_alex` with *Door locked*", LOCKED),
            ("`clear_notification` through `notify.mobile_app_alex`", CLEAR),
            ("`notify.mobile_app_alex` with `message: TTS`", SPOKEN),
        )
    },
    "`notify.family` with *Door open* / then `notify.family` with *Door closed*, its error for Sam's phone reported"
    " later / then `notify.family` with *Door locked* / then the error of *Door closed* is reported": Case(
        _action("family", **OPEN), SAM_FAILING_LATER, _action("family", **LOCKED), SAM_REPORTED
    ),
    # Which notification an answer belongs to
    "`notify.mobile_app_alex` with *Door open*, tag `door` / then `notify.mobile_app_alex` with *Window open*, tag"
    " `window` / then Alex taps the button of *Door open* on Android": Case(
        _with_button("mobile_app_alex", "Door open", tag="door"),
        _with_button("mobile_app_alex", "Window open", tag="window"),
        _alex_taps(message="Door open", tag="door"),
    ),
    **{
        "`notify.mobile_app_alex` with *Door open* / then `notify.mobile_app_alex` with *Window open* / then Alex taps"
        f" the button of *Door open* on {phone}": Case(
            _with_button("mobile_app_alex", "Door open"),
            _with_button("mobile_app_alex", "Window open"),
            _alex_taps(**sent),
        )
        for phone, sent in (("Android", {"message": "Door open"}), ("an iPhone", {}))
    },
    "`notify.mobile_app_alex` with *Door open*, tag `door` / then `notify.mobile_app_sam` with *Door open*, tag `door`"
    " / then Alex taps the button of *Door open* on Android": Case(
        _with_button("mobile_app_alex", "Door open", tag="door"),
        _with_button("mobile_app_sam", "Door open", tag="door"),
        _alex_taps(message="Door open", tag="door"),
    ),
}


def _code(text: str) -> str:
    return f"`{text}`"


def _under_group(record: NotificationRecord) -> str:
    """The calls under the record's group; a record without a group has none (a call to several notify entities keeps
    a call to each device, which marks its recipient instead), and a group is its channel. A record that breaks this
    shows its group and calls, which no table writes, so that the example fails."""

    if record.group is None and (not record.inner_calls or "," in record.channel):
        return NONE
    calls = ", ".join(sorted(_code(c.channel) + _ending(record, c) for c in record.inner_calls))
    if record.group != record.channel or not calls:
        return f"group {record.group}, calls {calls or NONE}"
    return calls


def _ending(record: NotificationRecord, call: Call) -> str:
    """How a call under the group ended, or that its device was answered."""
    answered = record.device_states.get(call.channel) is Status.ANSWERED
    return f" ({Status.ANSWERED})" if answered and not call.group else ending(call)


def _recipients(record: NotificationRecord) -> str:
    """The recipients; without a group, each marked with its state unless it is sent."""
    named = sorted((recipient_name(r), r.kind is not RecipientKind.PERSON) for r in record.recipients)
    marked = [
        (_code(name) if code else name)
        + ("" if record.group or (state := _state(record, name)) == Status.SENT else f" ({state})")
        for name, code in named
    ]
    return ", ".join(marked) or NONE


def _state(record: NotificationRecord, name: str) -> str:
    """A recipient's state: how its calls under the group ended, a device reached twice showing it when one of them
    arrived; the card's status for a call that shows no ending, unless the card is mixed, and without calls."""
    if not record.inner_calls and record.shown is Status.ANSWERED:
        return Status.ANSWERED
    calls = [c for c in record.inner_calls if device_name(c.channel) == name]
    endings = {_ending(record, c).strip(" ()") or Status.SENT for c in calls}
    if Status.SENT in endings or not endings:
        return record.status if record.status != Status.MIXED else Status.SENT
    return min(endings, key=DEVICE_RANK.index)


def _by_recipient(record: NotificationRecord) -> str:
    """The state of each recipient, as the tag tables write it; recipients in the same state together."""
    together: dict[str, list[str]] = {}
    for r in sorted(record.recipients, key=recipient_name):
        name = recipient_name(r)
        together.setdefault(_panel(_state(record, name)), []).append(
            name if r.kind is RecipientKind.PERSON else _code(name)
        )
    return ", ".join(f"{', '.join(names)}: {state}" for state, names in together.items())


def _recorded(records: list[NotificationRecord], tags: bool) -> list[tuple[str, ...]]:
    """What the records hold, as the example tables write it: the card's cells, or for the tag examples the status
    for each recipient."""
    if tags:
        return [(_by_recipient(r),) for r in records]
    return [(_code(r.channel), _under_group(r), _recipients(r), _panel(r.shown)) for r in records]


def _panel(status: str) -> str:
    """A status as the panel shows it."""
    return f"*{PANEL_TEXTS[f'status_{status}']}*"


def test_every_example_is_run_and_every_case_documented() -> None:
    assert EXAMPLES, "no example tables found"
    assert len(EXAMPLES) == len(DOCUMENTED), "an example is in the tables twice"
    assert sorted(DOCUMENTED) == sorted(CASES)
    for name, case in CASES.items():
        assert len(case.steps) == len(DOCUMENTED[name].after), f"one call for each row: {name}"


@pytest.mark.parametrize(
    "example",
    [
        pytest.param(example, marks=pytest.mark.xfail(reason=case.deviation, raises=AssertionError, strict=True))
        if case.deviation
        else example
        for example, case in sorted(CASES.items())
    ],
)
async def test_the_example_records_what_the_table_says(hass: HomeAssistant, example: str) -> None:
    case, documented = CASES[example], DOCUMENTED[example]
    await async_setup_home(hass, unavailable=case.unavailable, failing=case.failing)
    setup_speakers_and_chats(hass)
    runtime = await async_setup_journal(hass, case.skipped)

    for row, (step, expected) in enumerate(zip(case.steps, documented.after, strict=True), start=1):
        await step(hass)
        assert _recorded(await async_records(hass, runtime), documented.tags) == expected, f"after row {row}"


@pytest.mark.parametrize(
    ("service", "failing", "made"),
    [
        (
            "house",
            {SAMS_PHONE: [None, FAILED]},
            [
                ("notify.family", "notify.house", ""),
                ("notify.kids", "notify.house", ""),
                (ALEXS_PHONE, "notify.family", ""),
                (SAMS_PHONE, "notify.family", ""),
                (SAMS_PHONE, "notify.kids", " (failed)"),
            ],
        ),
        (
            "everyone",
            {},
            [
                ("notify.notify", "notify.everyone", ""),
                (ALEXS_PHONE, "notify.notify", ""),
                (SAMS_PHONE, "notify.notify", ""),
            ],
        ),
        ("notify", {}, [(ALEXS_PHONE, "notify.notify", ""), (SAMS_PHONE, "notify.notify", "")]),
        (
            "together",
            {},
            [
                ("notify.family", "notify.together", ""),
                (SAMS_PHONE, "notify.together", ""),
                (ALEXS_PHONE, "notify.family", ""),
                (SAMS_PHONE, "notify.family", ""),
            ],
        ),
    ],
)
async def test_each_call_under_the_group_names_the_group_that_made_it(
    hass: HomeAssistant, service: str, failing: dict[str, Any], made: list[tuple[str, str, str]]
) -> None:
    await async_setup_home(hass, failing=failing)
    runtime = await async_setup_journal(hass)

    await _action(service)(hass)

    (record,) = await async_records(hass, runtime)
    # In the order Home Assistant makes the calls: each level of groups after the one above it.
    assert [(c.channel, c.parent, ending(c)) for c in record.inner_calls] == made
