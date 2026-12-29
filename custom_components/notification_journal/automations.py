"""What automations get from the journal: events for recorded, failed, unconfirmed and answered notifications, and the
query action."""

from __future__ import annotations

from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from .const import DOMAIN, SERVICE_QUERY
from .models import (
    Answer,
    NotificationRecord,
    RecipientKind,
    Status,
    app_data,
    tag_of,
)
from .origin import OriginNames, origin_key
from .recipients import people_by_user
from .store import Query
from .websocket_api import FILTERS, current_people, filters, loaded_entry, scope_of, serialize


def event_data(hass: HomeAssistant, record: NotificationRecord, answer: Answer | None = None) -> dict[str, Any]:
    """Return a notification as the events carry it: what it said, to whom, from where, what failed or went
    unconfirmed, and the answer the event is for; people and origins with their current names, as the panel shows
    them."""
    key = origin_key(record.origin)
    states = record.device_states
    recipients = []
    for recipient in record.recipients:
        state = hass.states.get(recipient.id) if recipient.kind is RecipientKind.PERSON else None
        recipients.append({"id": recipient.id, "name": state.name if state else recipient.name})

    def calls(state: Status) -> list[dict[str, Any]]:
        return [
            {"channel": call.channel, "error": call.error}
            for call, own in zip(record.inner_calls, record.call_states, strict=True)
            if not call.group and own is state and states[call.channel] is state
        ]

    data = {
        "id": record.id,
        "time": record.time.isoformat(),
        "source": record.source,
        "channel": record.channel,
        "group": record.group,
        "title": record.title,
        "message": record.spoken_text or record.message,
        "recipients": recipients,
        "origin": {"key": key, "name": OriginNames(hass).name(key, record.origin.name)},
        "status": record.status.value,
        "tag": tag_of(record.data),
        "error": record.error,
        "failed_calls": calls(Status.FAILED),
        "unconfirmed_calls": calls(Status.UNCONFIRMED),
    }
    if answer is not None:
        data["answer"] = _answer_data(hass, record, answer)
    return data


def _answer_data(hass: HomeAssistant, record: NotificationRecord, answer: Answer) -> dict[str, Any]:
    """Return an answer with the title of its button and the person who tapped it, None for a user without one."""
    buttons = (button for button in app_data(record.data).get("actions") or () if isinstance(button, dict))
    title = next((button.get("title") for button in buttons if button.get("action") == answer.action), None)
    person = people_by_user(hass).get(answer.user_id or "")
    return {
        "action": answer.action,
        "title": title,
        "reply_text": answer.reply_text,
        "person": {"id": person.id, "name": person.name} if person else None,
        "time": answer.time.isoformat(),
    }


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the actions once."""

    async def _query(call: ServiceCall) -> ServiceResponse:
        if (entry := loaded_entry(hass)) is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        user_id = None
        if call.context.user_id is not None:
            if (user := await hass.auth.async_get_user(call.context.user_id)) is None:
                raise Unauthorized(context=call.context)
            user_id = scope_of(entry, user, call.context)
        page = await entry.runtime_data.store.async_query(Query(user_id=user_id, **filters(call.data)))
        people, names = current_people(hass), OriginNames(hass)
        return {
            "records": [serialize(hass, record, people, names, user_id=user_id) for record in page.records],
            "total": page.total,
        }

    hass.services.async_register(
        DOMAIN, SERVICE_QUERY, _query, schema=vol.Schema(FILTERS), supports_response=SupportsResponse.ONLY
    )
