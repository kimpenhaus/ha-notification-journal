# Recording

How the sources turn Home Assistant's calls into records. What a notify call is recorded as is fixed in [Notify calls](../how-it-records.md#notify-calls).

## Sources

Each source listens to `call_service` and reads the calls, never changes them. It names its listeners (`listeners()`); the integration registers them, and the [import](import.md) replays old events through them.

| Source | Module | Records |
|--------|--------|---------|
| notify | `sources/notify.py` | Legacy notify actions, `notify.send_message` |
| The bell | `sources/persistent.py` | `persistent_notification` |
| Telegram | `sources/telegram.py` | `telegram_bot` send actions with text; another action needs only an entry in `TEXT_FIELDS` |
| Speech | `sources/speech.py` | `tts.speak`, `assist_satellite.announce` |

## Targets of `notify.send_message`

`NotifySource._channels` reads them as Home Assistant does: `entity_id` as list or text (`cv.comp_entity_ids`), `all`, `none`, old-style groups, and areas, floors, labels and devices through `target.async_extract_referenced_entity_ids`, minus `exclude`. An entity selected indirectly counts only when available.

Several notify entities without a group keep a call per device in `inner_calls` (group entities replaced by their members, `recipients.entity_group_leaves`), so each has its own state.

A named notify entity that is unavailable or missing is a failed device with Home Assistant's warning as error (`_present`, `_fail_absent`); an unavailable group entity counts itself, not its members. The import checks no state: it cannot know it for a past call.

## Notify groups

A notify group calls its members right after its own call. Those calls are attached to the group's record, each with the group that made it (`Call.parent`), so the panel shows a tree. Older records have no parent and show their calls under their group.

A member call is matched to its group call by member and message, each once (`_GroupCall.members`), and by what links them (`NotifySource._parent`):

- **A notify group entity** calls its members in the context of its own call.
- **A legacy notify group** calls each in a new context without run or user, in tasks that keep the asyncio context of its call. Its member call belongs to the group call `current_group` names, else to the group call in the member call's run context (`runs.run_variable`), else to the latest group call outside a followed run (`_GroupCall.by_run`).

A member several groups call takes the groups in the order Home Assistant calls them, level by level (`_GroupReach.recorded`). Group entities among several targets of `notify.send_message` count too, without making the call a group (`_GroupCall.attached`).

Since 2026.7 a group call whose event came late no longer shares the asyncio context of its member calls ([Origin](origin.md#late-events)), hence the fallbacks. The import gives each event its own asyncio context, so a `current_group` it sets does not reach the next event.

## Do not record

An excluded action or entity drops out with what it reaches (`RecipientResolver`), and so does a group that reaches only excluded ones. A call is not recorded only when nothing is left. Speech and Telegram follow the same rule (`SpeechSource._speakers`).

## The Companion app's own action

Usually `notify.notify` (`recipients.companion_broadcast`): it sends to its phones itself, without calls of their own. Its record is therefore a group with one member call per phone it reaches, made when it is recorded; as a member of a legacy group it is a group under that group (`_attach`, `_with_phones`).

Its log lines name a phone at their end; `failures._named_phones` matches the longest name and gives up when several phones share it.

## Answers

`mobile_app_notification_action` comes in the context of the user who tapped. `store._add_answer` finds its notify record by the [rules for answers](../how-it-records.md#answers). Android's app puts all data of the push into the event, as text; iOS neither the tag nor the message.

## The bell, Telegram, speech

- **The bell** reports without the call's context. Its services run right after `call_service`, in the same asyncio context, so the listener hands the call over in a context variable. On start the source catches up with what changed meanwhile.
- **Telegram** takes the chats from the notify entities and `chat_id`, or the bot's first chat when the call names neither, as Telegram does. `notify.send_message` to its notify entities belongs to the notify source.
- **Speech** expands media player groups and resolves the targets of `assist_satellite.announce` with `helpers.target`. Calls without text are skipped.

Recipients of the bell and announcements count for every user (`EVERYONE`); Telegram chats belong to no user, so only administrators see them.

---

[Development](../../DEVELOPMENT.md) · [Failures and status →](failures-and-status.md)
