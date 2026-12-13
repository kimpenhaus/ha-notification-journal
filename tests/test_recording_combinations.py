"""Every combination of the building blocks of a notify call (docs/development/recording-tests.md), each checked against
what the rules of docs/how-it-records.md (*Notify calls*) make of it; how deviations are kept: AGENTS.md."""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from custom_components.notification_journal.models import NotificationRecord, Status

from .home import (
    FAILED,
    FLOORS,
    GROUP_ENTITIES,
    GROUPS,
    NOTIFY_ENTITIES,
    OLD_GROUPS,
    PAGER,
    PHONE_ENTITIES,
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
    person,
    recipient_name,
)
from .recording_deviations import DEVIATIONS

NOTIFY = "notify.notify"
SEND_MESSAGE = "notify.send_message"


@dataclass(frozen=True)
class Reached:
    """A call or a device the notify call reached: the channels it went through, itself last, and the data it got."""

    channel: str
    path: tuple[str, ...]
    data: Mapping[str, Any]
    left_out: bool = False
    """A notify entity the call names that Home Assistant left out, as it is unavailable or does not exist."""


@dataclass
class Reach:
    """What Home Assistant does with a notify call in the made-up home."""

    channels: list[str]
    group: str | None = None
    calls: list[Reached] = field(default_factory=list)
    devices: list[Reached] = field(default_factory=list)


def _merged(added: Mapping[str, Any], data: Mapping[str, Any]) -> dict[str, Any]:
    """The data of a group's call to a member: what the group adds for it, where the call has no value of its own."""
    merged = dict(data)
    for key, value in added.items():
        if key not in merged:
            merged[key] = value
        elif isinstance(value, Mapping) and isinstance(merged[key], Mapping):
            merged[key] = _merged(value, merged[key])
    return merged


def _resolved(data: Mapping[str, Any], unavailable: Sequence[str]) -> tuple[list[str], list[str]]:
    """The notify entities Home Assistant sends notify.send_message to, as it resolves the target, and those the
    call names that it leaves out, as they are unavailable or do not exist."""
    available = {e for e in [*NOTIFY_ENTITIES, *PHONE_ENTITIES, *GROUP_ENTITIES] if e not in unavailable}

    def named(selector: Mapping[str, Any]) -> set[str]:
        entity_ids = selector.get("entity_id", [])
        if isinstance(entity_ids, str):
            entity_ids = [part.strip().lower() for part in entity_ids.split(",")]
        found = set()
        for entity_id in entity_ids:
            if entity_id not in ("all", "none"):
                found |= {e for e in OLD_GROUPS.get(entity_id, [entity_id]) if e.startswith("notify.")}
        return found

    def selected(selector: Mapping[str, Any]) -> set[str]:
        found = available if str(selector.get("entity_id", "")).strip().lower() == "all" else named(selector)
        areas = {selector.get("area"), *FLOORS.get(selector.get("floor"), [])}
        for entity_id, where in NOTIFY_ENTITIES.items():
            device = selector.get("device")
            if (
                where["area"] in areas
                or selector.get("label") in where["labels"]
                or (device and where.get("device") == device)
            ):
                found.add(entity_id)
        return found

    excluded = selected(data.get("exclude", {}))
    return sorted((selected(data) - excluded) & available), sorted(named(data) - excluded - available)


def _reach(action: str, data: Mapping[str, Any], unavailable: Sequence[str] = ()) -> Reach | None:
    """What the call reaches: a notify group, notify.notify and a group entity alone are its group, and the calls
    they make are under it, down to the devices."""
    reach = Reach([action])

    def named(entity_id: str, data: Mapping[str, Any], path: tuple[str, ...], *, left_out: bool) -> None:
        """A notify entity the call names, a call under the group; a device that failed when it was left out."""
        reach.calls.append(Reached(entity_id, (*path, entity_id), data))
        if left_out:
            reach.devices.append(Reached(entity_id, (*path, entity_id), data, left_out=True))
        else:
            walk(entity_id, data, (*path, entity_id))

    def walk(action: str, data: Mapping[str, Any], path: tuple[str, ...]) -> None:
        if action in GROUPS:
            for member in GROUPS[action]:
                member_action, member_data = f"notify.{member['action']}", _merged(member.get("data", {}), data)
                # notify.send_message lists its entities under the group.
                if member_action != SEND_MESSAGE:
                    reach.calls.append(Reached(member_action, (*path, member_action), member_data))
                walk(member_action, member_data, (*path, member_action))
        elif action == NOTIFY:
            target = data.get("target")
            for phone in PHONES:
                if not target or f"webhook-{person(phone)}" in target:
                    reach.calls.append(Reached(phone, (*path, phone), data))
                    walk(phone, data, (*path, phone))
        elif action == SEND_MESSAGE:
            sent, left_out = _resolved(data, unavailable)
            for entity_id in [*sent, *left_out]:
                named(entity_id, data, path, left_out=entity_id in left_out)
        elif action in GROUP_ENTITIES:
            # The group entity's own call names every member.
            for member in GROUP_ENTITIES[action]:
                named(member, data, path, left_out=member in unavailable)
        else:
            reach.devices.append(Reached(action, path, data))

    if action != SEND_MESSAGE:
        walk(action, data, (action,))
        reach.group = action if reach.calls else None
        return reach
    sent, left_out = _resolved(data, unavailable)
    reach.channels = sorted([*sent, *left_out])
    if not reach.channels:
        return None
    for entity_id in sent:
        walk(entity_id, data, (entity_id,))
    reach.devices += [Reached(entity_id, (entity_id,), data, left_out=True) for entity_id in left_out]
    # A group entity among several targets adds its members to the recipients, without calls under it.
    if reach.channels == sent and len(sent) == 1 and sent[0] in GROUP_ENTITIES:
        reach.group = reach.channels[0]
    else:
        reach.calls = []
    return reach


@dataclass(frozen=True)
class Expected:
    """A notification as the rules make it: its channel, group, the calls under the group with how they ended, the
    recipients and the status."""

    channel: str
    group: str | None
    calls: tuple[str, ...]
    recipients: tuple[str, ...]
    status: str


def _left(reach: Reach | None, skipped: Sequence[str]) -> tuple[list[Reached], list[Reached]]:
    """The devices the call reached and the calls under its group, without what is skipped and what is reached only
    through it."""
    if reach is None:
        return [], []
    devices = [d for d in reach.devices if not set(d.path) & set(skipped)]
    calls = [
        c
        for c in reach.calls
        if not set(c.path) & set(skipped) and any(d.path[: len(c.path)] == c.path for d in devices)
    ]
    return devices, calls


def _ended(error: str | None) -> str:
    """How a call ended with the error it got: a timeout leaves it unconfirmed."""
    return Status.SENT if error is None else Status.UNCONFIRMED if error == TIMEOUT else Status.FAILED


def _expected(
    reach: Reach | None,
    skipped: Sequence[str] = (),
    failing: Mapping[str, str] | None = None,
    tagged: Mapping[str, str] | None = None,
) -> Expected | None:
    """The notification the rules make of a reach. Each device has its own state: how its call ended, or what a later
    tag did on a phone (`tagged`); a device reached twice has the best state of its calls. A notify entity Home
    Assistant left out failed. A notify entity raises its error, which every device of its notify.send_message call
    gets, as Home Assistant raises only the first: failed, or unconfirmed for a timeout.
    The status is the state the devices share, mixed when they differ."""
    failing, tagged = failing or {}, tagged or {}
    devices, calls = _left(reach, skipped)
    if reach is None or not devices:
        return None

    def call_of(device: Reached) -> tuple[str, ...]:
        """The notify.send_message call the device was reached through: the whole call without a group."""
        return device.path[: device.path.index(SEND_MESSAGE) + 1] if SEND_MESSAGE in device.path else ()

    entities = {*NOTIFY_ENTITIES, *PHONE_ENTITIES}
    raised = {
        call_of(d): failing[d.channel]
        for d in reach.devices
        if d.channel in entities and d.channel in failing and not d.left_out
    }

    def state(device: Reached) -> str:
        if device.channel in tagged:
            return tagged[device.channel]
        if device.left_out:
            return Status.FAILED
        error = raised.get(call_of(device)) if device.channel in entities else failing.get(device.channel)
        return _ended(error)

    order = [Status.SENT, Status.UNCONFIRMED, Status.REPLACED, Status.WITHDRAWN, Status.FAILED]
    ended = {d.path: state(d) for d in devices}
    states: dict[str, set[str]] = {}
    for d in devices:
        states.setdefault(device_name(d.channel), set()).add(ended[d.path])
    shown = {min(found, key=order.index) for found in states.values()}
    marks = tuple(
        sorted(
            c.channel + ("" if (end := ended.get(c.path, Status.SENT)) == Status.SENT else f" ({end})") for c in calls
        )
    )
    status = shown.pop() if len(shown) == 1 else Status.MIXED
    return Expected(", ".join(sorted(reach.channels)), reach.group, marks, tuple(sorted(states)), status)


def _tagged(reach: Reach | None, skipped: Sequence[str], recorded: bool) -> set[str]:
    """The phones the call reached with a tag, without skipped phones: of those it is recorded with, or all its tag
    acts on, also through a skipped channel."""
    if reach is None:
        return set()
    devices = _left(reach, skipped)[0] if recorded else [d for d in reach.devices if d.channel not in skipped]
    return {d.channel for d in devices if d.channel in PHONES and d.data.get("data", {}).get("tag")}


def _recorded(record: NotificationRecord) -> Expected:
    return Expected(
        record.channel,
        record.group,
        # A call without a group to several notify entities keeps a call to each device, which marks its recipient.
        ()
        if record.group is None and "," in record.channel
        else tuple(sorted(c.channel + ending(c) for c in record.inner_calls)),
        tuple(sorted(recipient_name(r) for r in record.recipients)),
        record.status,
    )


TARGETS = {
    "notify.tv": {"entity_id": ["notify.tv"]},
    "notify.kitchen_display and notify.tv": {"entity_id": ["notify.kitchen_display", "notify.tv"]},
    "both phone entities": {"entity_id": list(PHONE_ENTITIES)},
    "'notify.kitchen_display, NOTIFY.TV'": {"entity_id": "notify.kitchen_display, NOTIFY.TV"},
    "all": {"entity_id": "all"},
    "none": {"entity_id": "none"},
    "the area Downstairs": {"area": "Downstairs"},
    "the area Downstairs, exclude notify.tv": {"area": "Downstairs", "exclude": {"entity_id": ["notify.tv"]}},
    "notify.displays": {"entity_id": ["notify.displays"]},
    "notify.displays and notify.tv": {"entity_id": ["notify.displays", "notify.tv"]},
    "notify.kitchen_display and notify.missing": {"entity_id": ["notify.kitchen_display", "notify.missing"]},
    "group.screens": {"entity_id": "group.screens"},
    "the floor Ground floor": {"floor": "Ground floor"},
    "the label Screens": {"label": "Screens"},
    "the device TV set": {"device": "TV set"},
    "all, exclude the label Screens": {"entity_id": "all", "exclude": {"label": "Screens"}},
    "notify.everywhere": {"entity_id": ["notify.everywhere"]},
    "the area Downstairs and notify.displays": {"area": "Downstairs", "entity_id": ["notify.displays"]},
}
"""The targets of notify.send_message."""
CALLS: dict[str, tuple[str, dict[str, Any]]] = {
    **{phone: (phone, {}) for phone in PHONES},
    NOTIFY: (NOTIFY, {}),
    "notify.notify to Sam": (NOTIFY, {"target": ["webhook-sam"]}),
    **{group: (group, {}) for group in GROUPS},
    PAGER: (PAGER, {}),
    **{f"send_message to {label}": (SEND_MESSAGE, target) for label, target in TARGETS.items()},
}
SKIPPED = {
    "nothing skipped": [],
    "Alex's phone skipped": ["notify.mobile_app_alex"],
    "Sam's phone skipped": ["notify.mobile_app_sam"],
    "both phones skipped": list(PHONES),
    "notify.notify skipped": [NOTIFY],
    "notify.family skipped": ["notify.family"],
    "notify.kids skipped": ["notify.kids"],
    "the pager skipped": [PAGER],
    "notify.tv skipped": ["notify.tv"],
    "the hall display skipped": ["notify.hall_display"],
    "notify.displays skipped": ["notify.displays"],
    "both displays skipped": GROUP_ENTITIES["notify.displays"],
    "notify.everywhere skipped": ["notify.everywhere"],
}
FAILING: dict[str, dict[str, str]] = {
    "Alex's phone fails": {"notify.mobile_app_alex": FAILED},
    "Sam's phone fails": {"notify.mobile_app_sam": FAILED},
    "both phones fail": {"notify.mobile_app_alex": FAILED, "notify.mobile_app_sam": FAILED},
    "Sam's phone times out": {"notify.mobile_app_sam": TIMEOUT},
    "Alex's phone fails, Sam's times out": {"notify.mobile_app_alex": FAILED, "notify.mobile_app_sam": TIMEOUT},
    "the pager fails": {PAGER: "Pager unreachable"},
    "notify.tv fails": {"notify.tv": "The TV is off"},
    "kitchen display fails": {"notify.kitchen_display": "The kitchen display is off"},
    "Sam's phone entity times out": {"notify.sam_phone": TIMEOUT},
}
"""Errors, each tried with the calls that reach what fails, from an automation: a raised error is only in its trace."""
TAG_SKIPPED = ("nothing skipped", "Sam's phone skipped", "notify.kids skipped")
"""The skips each pair of calls with a tag is tried with."""
TAG_FAILING = {"Sam's phone fails first": [FAILED, None], "Sam's phone fails then": [None, FAILED]}
"""The errors the pairs of calls with a tag that reach Sam's phone once each are tried with, push by push."""


@dataclass
class Combination:
    """The calls made one after the other, with what the rules expect of them; the setup they run in."""

    calls: list[tuple[str, dict[str, Any]]]
    expected: list[Expected | None]
    skipped: Sequence[str] = ()
    unavailable: Sequence[str] = ()
    failing: Mapping[str, str | list[str | None]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.expected = [e for e in self.expected if e]


def _with_tag(action: str, data: dict[str, Any], message: str) -> tuple[str, dict[str, Any]]:
    """The call with the tag, unless its group adds it for a member."""
    adds_tag = any(member.get("data", {}).get("data", {}).get("tag") for member in GROUPS.get(action, []))
    return action, {**data, **({} if adds_tag else TAG), "message": message}


_TAG_CALLS = (
    ("Door closed", Status.REPLACED, "then {}, tag"),
    ("clear_notification", Status.WITHDRAWN, "clear_notification via {}"),
)
"""The second call of a pair with a tag: a newer notification or the command, what it makes of the first one and
its name."""


def _failed(failing: Mapping[str, str] | None) -> set[str]:
    """The phones whose push failed, which a timeout did not."""
    return {phone for phone, error in (failing or {}).items() if _ended(error) == Status.FAILED}


def _tag_pair(
    calls: list[tuple[str, dict[str, Any]]],
    status: str,
    skipped: Sequence[str],
    failing_first: Mapping[str, str] | None = None,
    failing_then: Mapping[str, str] | None = None,
) -> list[Expected | None]:
    """A notification with a tag, then a newer one or the command with it: the earlier one is replaced or withdrawn on
    each phone that shows it, as its push did not fail, and that the later one reached and did not fail for."""
    reaches = [_reach(*call) for call in calls]
    acting = _tagged(reaches[1], skipped, recorded=False) - _failed(failing_then)
    gone = _tagged(reaches[0], skipped, recorded=True) & acting - _failed(failing_first)
    first = _expected(reaches[0], skipped, failing_first, dict.fromkeys(gone, status))
    # clear_notification is a command to the Companion app: only what is no phone gets it as a text.
    second_skipped = [*skipped, *PHONES] if status == Status.WITHDRAWN else skipped
    return [first, _expected(reaches[1], second_skipped, failing_then)]


def _combinations() -> dict[str, Combination]:
    combinations: dict[str, Combination] = {}
    for (label, call), (skip, skipped) in itertools.product(CALLS.items(), SKIPPED.items()):
        combinations[f"{label} | no error | {skip}"] = Combination([call], [_expected(_reach(*call), skipped)], skipped)
    for label, call in CALLS.items():
        if call[0] == SEND_MESSAGE:
            expected = _expected(_reach(*call, unavailable=["notify.tv"]))
            combinations[f"{label} | no error | notify.tv unavailable"] = Combination(
                [call], [expected], unavailable=["notify.tv"]
            )
    for (label, call), (fails, failing), skip in itertools.product(
        CALLS.items(), FAILING.items(), ("nothing skipped", "Sam's phone skipped")
    ):
        reach = _reach(*call)
        reached = {d.channel for d in reach.devices} if reach else set()
        if reached & set(failing) and (skip == "nothing skipped" or "notify.mobile_app_sam" in reached):
            expected = _expected(reach, SKIPPED[skip], failing)
            combinations[f"{label} | {fails} | {skip}"] = Combination(
                [call], [expected], SKIPPED[skip], failing=failing
            )

    # Home Assistant refuses a tag in the data of notify.send_message, which notify.lounge would pass on.
    tagged = {label: call for label, call in CALLS.items() if call[0] != SEND_MESSAGE and label != "notify.lounge"}
    for (first, (a1, d1)), (second, (a2, d2)), skip in itertools.product(tagged.items(), tagged.items(), TAG_SKIPPED):
        for message, status, then in _TAG_CALLS:
            calls = [_with_tag(a1, d1, "Door open"), _with_tag(a2, d2, message)]
            expected = _tag_pair(calls, status, SKIPPED[skip])
            combinations[f"{first}, tag | {then.format(second)} | {skip}"] = Combination(calls, expected, SKIPPED[skip])
    for (first, (a1, d1)), (second, (a2, d2)) in itertools.product(tagged.items(), tagged.items()):
        # A push that fails, on a phone each call reaches once.
        reaches = [_reach(a1, d1), _reach(a2, d2)]
        if None in reaches or any([d.channel for d in r.devices].count("notify.mobile_app_sam") != 1 for r in reaches):
            continue
        for (fails, pushes), (message, status, then) in itertools.product(TAG_FAILING.items(), _TAG_CALLS):
            calls = [_with_tag(a1, d1, "Door open"), _with_tag(a2, d2, message)]
            errors = [{"notify.mobile_app_sam": e} if e else {} for e in pushes]
            expected = _tag_pair(calls, status, [], *errors)
            combinations[f"{first}, tag | {then.format(second)} | {fails}"] = Combination(
                calls, expected, failing={"notify.mobile_app_sam": pushes}
            )
    return combinations


COMBINATIONS = _combinations()


@pytest.fixture(autouse=True)
async def enable_event_loop_debug() -> None:
    """Keep the event loop out of debug mode, which pytest-homeassistant turns on for each test: it doubles the time of
    these combinations, and the other tests run the same code with it."""


def _deviation(name: str) -> str | None:
    """The decisions on issue #230 that fix the combination, if the journal does not meet it yet."""
    parts = set(name.split(" | "))
    return "; ".join(reason for reason, matches in DEVIATIONS.items() if any(set(m) <= parts for m in matches)) or None


def test_every_deviation_matches_a_combination() -> None:
    names = [set(name.split(" | ")) for name in COMBINATIONS]
    for reason, matches in DEVIATIONS.items():
        for match in matches:
            assert any(set(match) <= parts for parts in names), f"{reason}: {match}"


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(name, marks=pytest.mark.xfail(reason=reason, raises=AssertionError, strict=True))
        if (reason := _deviation(name))
        else name
        for name in COMBINATIONS
    ],
)
async def test_the_combination_records_what_the_rules_say(hass: HomeAssistant, name: str) -> None:
    combination = COMBINATIONS[name]
    await async_setup_home(hass, unavailable=combination.unavailable, failing=combination.failing)
    runtime = await async_setup_journal(hass, combination.skipped)

    if combination.failing:
        await async_run_automation(hass, *combination.calls)
    else:
        for action, data in combination.calls:
            await async_action(hass, action, **data)

    assert [_recorded(record) for record in await async_records(hass, runtime)] == combination.expected
