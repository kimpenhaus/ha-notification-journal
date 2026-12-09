"""Every combination of the building blocks of a notify call (DEVELOPMENT.md, *Recording tests*), each checked against
what the rules of docs/how-it-records.md (*Notify calls*) make of it; how deviations are kept: AGENTS.md."""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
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
    PHONES,
    TAG,
    TIMEOUT,
    async_action,
    async_records,
    async_run_automation,
    async_setup_home,
    async_setup_journal,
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


def _resolved(data: Mapping[str, Any], unavailable: Sequence[str]) -> list[str]:
    """The notify entities Home Assistant sends notify.send_message to, as it resolves the target."""
    available = {e for e in [*NOTIFY_ENTITIES, *GROUP_ENTITIES] if e not in unavailable}

    def selected(selector: Mapping[str, Any]) -> set[str]:
        named = selector.get("entity_id", [])
        if isinstance(named, str):
            named = [part.strip().lower() for part in named.split(",")]
        found = set()
        for entity_id in named:
            found |= available if entity_id == "all" else set(OLD_GROUPS.get(entity_id, [entity_id]))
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

    return sorted((selected(data) - selected(data.get("exclude", {}))) & available)


def _reach(action: str, data: Mapping[str, Any], unavailable: Sequence[str] = ()) -> Reach | None:
    """What the call reaches: a notify group, notify.notify and a group entity alone are its group, and the calls
    they make are under it, down to the devices."""
    reach = Reach([action])

    def walk(action: str, data: Mapping[str, Any], path: tuple[str, ...]) -> None:
        if action in GROUPS:
            for member in GROUPS[action]:
                member_action, member_data = f"notify.{member['action']}", _merged(member.get("data", {}), data)
                # notify.notify lists its phones under the group, notify.send_message its entities.
                if member_action not in (NOTIFY, SEND_MESSAGE):
                    reach.calls.append(Reached(member_action, (*path, member_action), member_data))
                walk(member_action, member_data, (*path, member_action))
        elif action == NOTIFY:
            target = data.get("target")
            for phone in PHONES:
                if not target or f"webhook-{person(phone)}" in target:
                    reach.calls.append(Reached(phone, (*path, phone), data))
                    walk(phone, data, (*path, phone))
        elif action == SEND_MESSAGE:
            for entity_id in _resolved(data, unavailable):
                reach.calls.append(Reached(entity_id, (*path, entity_id), data))
                walk(entity_id, data, (*path, entity_id))
        elif action in GROUP_ENTITIES:
            for member in GROUP_ENTITIES[action]:
                if member not in unavailable:
                    reach.calls.append(Reached(member, (*path, member), data))
                    walk(member, data, (*path, member))
        else:
            reach.devices.append(Reached(action, path, data))

    if action != SEND_MESSAGE:
        walk(action, data, (action,))
        reach.group = action if reach.calls else None
        return reach
    reach.channels = _resolved(data, unavailable)
    if not reach.channels:
        return None
    for entity_id in reach.channels:
        walk(entity_id, data, (entity_id,))
    # A group entity among several targets adds its members to the recipients, without calls under it.
    if len(reach.channels) == 1 and reach.channels[0] in GROUP_ENTITIES:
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
    status: Status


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


def _expected(
    reach: Reach | None, skipped: Sequence[str] = (), failing: Mapping[str, str] | None = None
) -> Expected | None:
    """The notification the rules make of a reach: errors count for each device; a notify entity raises its error,
    which fails the whole call, as Home Assistant does not say which of its entities it came from."""
    failing = failing or {}
    devices, calls = _left(reach, skipped)
    if reach is None or not devices:
        return None

    def ended(channel: str) -> str:
        error = None if channel in NOTIFY_ENTITIES else failing.get(channel)
        return "" if error is None else " (unconfirmed)" if error == TIMEOUT else " (failed)"

    ends = {ended(d.channel) for d in devices}
    if any(d.channel in failing for d in devices if d.channel in NOTIFY_ENTITIES) or ends == {" (failed)"}:
        status = Status.FAILED
    elif " (failed)" in ends:
        status = Status.PARTIAL
    else:
        status = Status.UNCONFIRMED if " (unconfirmed)" in ends else Status.SENT
    names = {person(d.channel).title() if d.channel in PHONES else d.channel for d in devices}
    marks = tuple(sorted(c.channel + ended(c.channel) for c in calls))
    return Expected(", ".join(sorted(reach.channels)), reach.group, marks, tuple(sorted(names)), status)


def _tagged(reach: Reach | None, skipped: Sequence[str]) -> set[str]:
    """The phones the call's tag acts on: those it reached with a tag, without skipped ones."""
    return {d.channel for d in _left(reach, skipped)[0] if d.channel in PHONES and d.data.get("data", {}).get("tag")}


def _recorded(record: NotificationRecord) -> Expected:
    return Expected(
        record.channel,
        record.group,
        tuple(sorted(c.channel + ending(c) for c in record.inner_calls)),
        tuple(sorted(recipient_name(r) for r in record.recipients)),
        record.status,
    )


TARGETS = {
    "notify.tv": {"entity_id": ["notify.tv"]},
    "notify.kitchen_display and notify.tv": {"entity_id": ["notify.kitchen_display", "notify.tv"]},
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
FAILING = {
    "Alex's phone fails": {"notify.mobile_app_alex": FAILED},
    "Sam's phone fails": {"notify.mobile_app_sam": FAILED},
    "both phones fail": {"notify.mobile_app_alex": FAILED, "notify.mobile_app_sam": FAILED},
    "Sam's phone times out": {"notify.mobile_app_sam": TIMEOUT},
    "Alex's phone fails, Sam's times out": {"notify.mobile_app_alex": FAILED, "notify.mobile_app_sam": TIMEOUT},
    "the pager fails": {PAGER: "Pager unreachable"},
    "notify.tv fails": {"notify.tv": "The TV is off"},
    "kitchen display fails": {"notify.kitchen_display": "The kitchen display is off"},
}
"""Errors, each tried with the calls that reach what fails, from an automation: a raised error is only in its trace."""


@dataclass
class Combination:
    """The calls made one after the other, with what the rules expect of them; the setup they run in."""

    calls: list[tuple[str, dict[str, Any]]]
    expected: list[Expected | None]
    skipped: Sequence[str] = ()
    unavailable: Sequence[str] = ()
    failing: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.expected = [e for e in self.expected if e]


def _with_tag(action: str, data: dict[str, Any], message: str) -> tuple[str, dict[str, Any]]:
    """The call with the tag, unless its group adds it for a member."""
    adds_tag = any(member.get("data", {}).get("data", {}).get("tag") for member in GROUPS.get(action, []))
    return action, {**data, **({} if adds_tag else TAG), "message": message}


def _combinations() -> dict[str, Combination]:
    combinations: dict[str, Combination] = {}
    for (label, call), (skip, skipped) in itertools.product(CALLS.items(), SKIPPED.items()):
        combinations[f"{label} | {skip}"] = Combination([call], [_expected(_reach(*call), skipped)], skipped)
    for label, call in CALLS.items():
        if call[0] == SEND_MESSAGE:
            expected = _expected(_reach(*call, unavailable=["notify.tv"]))
            combinations[f"{label} | notify.tv unavailable"] = Combination(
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
    for (first, (a1, d1)), (second, (a2, d2)), skip in itertools.product(
        tagged.items(), tagged.items(), ("nothing skipped", "Sam's phone skipped")
    ):
        skipped = SKIPPED[skip]
        for message, status, then in (
            ("Door closed", Status.REPLACED, f"then {second}, tag"),
            ("clear_notification", Status.WITHDRAWN, f"clear_notification via {second}"),
        ):
            calls = [_with_tag(a1, d1, "Door open"), _with_tag(a2, d2, message)]
            reaches = [_reach(*call) for call in calls]
            first_expected = _expected(reaches[0], skipped)
            phones = _tagged(reaches[0], skipped)
            gone = phones & _tagged(reaches[1], skipped)
            if first_expected and gone:
                marks = tuple(sorted(f"{c} ({status})" if c in gone else c for c in first_expected.calls))
                first_status = status if gone == phones else first_expected.status
                first_expected = replace(first_expected, calls=marks, status=first_status)
            # clear_notification is a command to the Companion app: only what is no phone gets it as a text.
            second_skipped = [*skipped, *PHONES] if status is Status.WITHDRAWN else skipped
            expected = [first_expected, _expected(reaches[1], second_skipped)]
            combinations[f"{first}, tag | {then} | {skip}"] = Combination(calls, expected, skipped)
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
