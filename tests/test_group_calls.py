"""Tests of telling a group's calls to its members from other calls made at the same time."""

import asyncio
import contextvars

import pytest
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.setup import async_setup_component

from .home import async_action, async_records, async_setup_home, async_setup_journal, async_start_automations


def _summary(records: list) -> list[tuple[str, list[str]]]:
    return sorted((record.channel, sorted(call.channel for call in record.inner_calls)) for record in records)


async def _automations(hass: HomeAssistant, *actions: str, with_id: bool = True) -> None:
    """One automation for each notify action, all started by the same state change, whose calls reach the listeners
    late."""
    await async_start_automations(
        hass,
        *(
            {
                **({"id": f"step_{index}"} if with_id else {}),
                "alias": f"Step {index}",
                "actions": [{"action": action, "data": {"message": "Dinner"}}],
            }
            for index, action in enumerate(actions)
        ),
        late=True,
    )
    await hass.async_block_till_done()


async def test_a_call_to_a_member_in_another_context_is_not_the_group_entitys(hass: HomeAssistant) -> None:
    await async_setup_home(hass, unavailable=["notify.kitchen_display"])
    runtime = await async_setup_journal(hass)

    for target in ("notify.displays", "notify.kitchen_display"):
        await async_action(hass, "notify.send_message", entity_id=target)

    assert _summary(await async_records(hass, runtime)) == [
        ("notify.displays", ["notify.hall_display", "notify.kitchen_display"]),
        ("notify.kitchen_display", []),
    ]


async def test_a_call_to_a_member_by_another_automation_is_not_the_legacy_groups(hass: HomeAssistant) -> None:
    await async_setup_home(hass)
    runtime = await async_setup_journal(hass)

    await _automations(hass, "notify.family", "notify.mobile_app_alex")

    records = await async_records(hass, runtime)
    assert _summary(records) == [
        ("notify.family", ["notify.mobile_app_alex", "notify.mobile_app_sam"]),
        ("notify.mobile_app_alex", []),
    ]
    assert {record.channel: record.origin.entity_id for record in records} == {
        "notify.family": "automation.step_0",
        "notify.mobile_app_alex": "automation.step_1",
    }


@pytest.mark.parametrize("with_id", [True, False], ids=["with_id", "without_id"])
async def test_calls_of_two_automations_to_the_same_legacy_group_each_have_their_members(
    hass: HomeAssistant, with_id: bool
) -> None:
    await async_setup_home(hass)
    runtime = await async_setup_journal(hass)

    await _automations(hass, "notify.family", "notify.family", with_id=with_id)

    records = await async_records(hass, runtime)
    assert _summary(records) == [("notify.family", ["notify.mobile_app_alex", "notify.mobile_app_sam"])] * 2
    assert {record.origin.entity_id for record in records} == {"automation.step_0", "automation.step_1"}


async def test_a_call_by_an_integration_to_a_member_is_not_the_legacy_group_an_automation_called(
    hass: HomeAssistant,
) -> None:
    await async_setup_home(hass)
    runtime = await async_setup_journal(hass)

    calls: list[asyncio.Task] = []

    @callback
    def integration(event: Event) -> None:
        """Calls the member from a task of its own, which runs before the group's member calls."""
        if event.data["service"] == "family":
            call = hass.services.async_call("notify", "mobile_app_alex", {"message": "Dinner"}, context=Context())
            calls.append(asyncio.create_task(call, context=contextvars.Context()))

    hass.bus.async_listen(EVENT_CALL_SERVICE, integration)
    await async_start_automations(
        hass, {"id": "dinner", "actions": [{"action": "notify.family", "data": {"message": "Dinner"}}]}
    )
    await asyncio.gather(*calls)
    await hass.async_block_till_done()

    records = await async_records(hass, runtime)
    assert _summary(records) == [
        ("notify.family", ["notify.mobile_app_alex", "notify.mobile_app_sam"]),
        ("notify.mobile_app_alex", []),
    ]
    alex = next(record for record in records if record.channel == "notify.mobile_app_alex")
    assert alex.origin.entity_id is None


async def test_a_call_by_a_user_to_a_member_is_not_the_legacy_groups(hass: HomeAssistant, hass_admin_user) -> None:
    await async_setup_home(hass)
    runtime = await async_setup_journal(hass)

    await asyncio.gather(
        hass.services.async_call("notify", "family", {"message": "Dinner"}, blocking=True, context=Context()),
        hass.services.async_call(
            "notify",
            "mobile_app_alex",
            {"message": "Dinner"},
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        ),
    )
    await hass.async_block_till_done()

    records = await async_records(hass, runtime)
    assert _summary(records) == [
        ("notify.family", ["notify.mobile_app_alex", "notify.mobile_app_sam"]),
        ("notify.mobile_app_alex", []),
    ]
    alex = next(record for record in records if record.channel == "notify.mobile_app_alex")
    assert alex.origin.user_id == hass_admin_user.id


@pytest.mark.parametrize("late", [False, True], ids=["event", "state"])
async def test_calls_of_a_script_to_a_legacy_group_have_their_members(hass: HomeAssistant, late: bool) -> None:
    await async_setup_home(hass)
    runtime = await async_setup_journal(hass)
    script = {"dinner": {"sequence": [{"action": "notify.family", "data": {"message": "Dinner"}}]}}
    assert await async_setup_component(hass, "script", {"script": script})

    await async_start_automations(hass, {"alias": "Kitchen", "actions": [{"action": "script.dinner"}]}, late=late)
    await hass.async_block_till_done()

    records = await async_records(hass, runtime)
    assert _summary(records) == [("notify.family", ["notify.mobile_app_alex", "notify.mobile_app_sam"])]
    assert records[0].origin.entity_id == "script.dinner"
