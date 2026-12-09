# How it records

Notification Journal records what your home sends as it goes out, without changing a single automation. This page is the reference for what it records from each source, by which rules it records a notify call, and how it follows what happens to a notification afterwards.

## Sources

| Source | What it records |
|--------|-----------------|
| **Notify actions** | The Companion app, notify groups, notify entities and every other notify integration; what the Companion app speaks on Android (`message: TTS`) with the spoken text. Each call is recorded by the rules under [Notify calls](#notify-calls). |
| **The bell** | Home Assistant's own notifications under the bell in the sidebar (discovered devices, failed logins, `persistent_notification.create`), including when and by whom they were dismissed. |
| **Spoken announcements** | Announcements with text: `tts.speak` on media players and `assist_satellite.announce` on voice satellites. |
| **Telegram** | Messages, captioned photos, videos and files, and polls sent with the Telegram bot's own actions, named after the chats. |

Each source can be turned off in the [configuration](configuration.md); *Do not record* skips single channels of any source.

## Notify calls

Every notify call is recorded by the same five rules, whatever kind of call it is: a phone's action, a notify group, the Companion app's `notify.notify`, or `notify.send_message` to notify entities, areas or a group entity.

| Rule | What it says |
|------|--------------|
| [Recipients](#recipients) | The recipients are who and what the notification reached, without what *Do not record* skips. |
| [Groups](#groups) | Under a group are the calls it made, down to the devices it reached. |
| [Skipped channels](#skipped-channels) | A call is not recorded only when nothing it reached is left. |
| [Failures](#failures) | Errors count for each device: some failed is *Partly failed*, all failed is *Failed*, a push nobody confirmed is *Unconfirmed*. |
| [Tags](#tags) | A tag acts on each phone the notification reached, without what *Do not record* skips; the notification is *Replaced* or *Withdrawn* once none of them shows it. |

A call makes one notification, on the card with its **channel** (the action, or the notify entities Home Assistant sent it to), its **group** when it went to one notify group, the **calls under the group**, and its **recipients**. The examples below assume this made-up home:

- Alex and Sam, each with a person and a phone with the Companion app: `notify.mobile_app_alex` and `notify.mobile_app_sam`, and the app's own `notify.notify`, which reaches both phones.
- Notify groups (the [group integration](https://www.home-assistant.io/integrations/group/#notify-groups)): `notify.family` (both phones), `notify.kids` (Sam's phone), `notify.house` (`notify.family` and `notify.kids`, so it reaches Sam's phone twice), `notify.everyone` (`notify.notify`) and `notify.staff` (Alex's phone and `notify.pager`, the action of a pager integration).
- Notify entities `notify.kitchen_display`, `notify.hall_display` and `notify.tv`, all three in the area *Downstairs*, and the notify group entity `notify.displays` over the two displays.

In the examples, each row is one call: *Reaches* is what Home Assistant sends it to, the columns after it what the card of its notification shows. A row that starts with *then* is a later call of the same example.

### Recipients

The recipients are who and what the notification reached, as Home Assistant resolves the call's targets: a phone with the Companion app counts as its person (as the phone when no person has it), any other notify entity or action as itself, and a group as what it reaches. A notify entity can be named in a list or in a text separated by commas, in any case; `entity_id: all` is every notify entity that is available. What Home Assistant does not send to is no recipient and not in the channel: what an `exclude` block leaves out, an entity that is unavailable or does not exist, and the members of an old-style group (`group.…`) that are no notify entities.

| Call | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|-----------------|------------|--------|
| `notify.mobile_app_alex` | Alex's phone | `notify.mobile_app_alex` | – | Alex | *Sent* |
| `notify.send_message` to `notify.tv` | the TV | `notify.tv` | – | `notify.tv` | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv` | the kitchen display, the TV | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display`, `notify.tv` | *Sent* |
| `notify.send_message` to the area *Downstairs*, `exclude` `notify.tv` | the kitchen display, the hall display | `notify.hall_display, notify.kitchen_display` | – | `notify.hall_display`, `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable | the kitchen display | `notify.kitchen_display` | – | `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.tv`, the TV unavailable | nothing | not recorded | – | – | – |

### Groups

A call to one notify group is one notification, with the group as its channel and its group. Under the group are the calls it made to its members, each as often as the group made it, nested groups included, so you see which devices it reached. What a group adds to a member's call counts for that member: its `target`, its tag.

The Companion app's `notify.notify` counts as a group of the phones it reaches: every phone, or those its `target` names. As a member of a notify group, its phones are listed under that group. A notify group entity among several targets of one `notify.send_message` adds its members to the recipients, without calls of its own under it.

| Call | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|-----------------|------------|--------|
| `notify.family` | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.house` | Alex's phone once, Sam's phone twice (through `notify.family` and `notify.kids`) | `notify.house` | `notify.family`, `notify.kids`, `notify.mobile_app_alex`, `notify.mobile_app_sam`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.notify` | Alex's phone, Sam's phone | `notify.notify` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.notify` with `target` Sam's phone | Sam's phone | `notify.notify` | `notify.mobile_app_sam` | Sam | *Sent* |
| `notify.everyone` | Alex's phone, Sam's phone (through `notify.notify`) | `notify.everyone` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.send_message` to `notify.displays` | the kitchen display, the hall display | `notify.displays` | `notify.hall_display`, `notify.kitchen_display` | `notify.hall_display`, `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.displays` and `notify.tv` | the kitchen display, the hall display, the TV | `notify.displays, notify.tv` | – | `notify.hall_display`, `notify.kitchen_display`, `notify.tv` | *Sent* |
| `notify.family` with the text *Dinner* | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| then `notify.mobile_app_alex` with the same text | Alex's phone | `notify.mobile_app_alex` | – | Alex | *Sent* |

### Skipped channels

A channel listed under *Do not record* in the [configuration](configuration.md) is left out of the notification, and so is what the call reaches only through it: it is no recipient and no call under the group. The channel still names what Home Assistant sent to. A call is not recorded only when nothing it reached is left.

| Call | Skipped | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|---------|-----------------|------------|--------|
| `notify.family` | Sam's phone | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex` | Alex | *Sent* |
| `notify.family` | both phones | Alex's phone, Sam's phone | not recorded | – | – | – |
| `notify.family` | the group | Alex's phone, Sam's phone | not recorded | – | – | – |
| `notify.house` | Sam's phone, so `notify.kids` reaches no one left | Alex's phone once, Sam's phone twice | `notify.house` | `notify.family`, `notify.mobile_app_alex` | Alex | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv` | `notify.tv` | the kitchen display, the TV | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display` | *Sent* |

## Import from the recorder

On first setup it imports what Home Assistant's [recorder](https://www.home-assistant.io/integrations/recorder/) still holds (10 days by default): notify calls, spoken announcements, Telegram messages and the answers to buttons.

> [!NOTE]
> The automation or script that sent them comes from the recorded context. A notification an integration sent shows as unknown, and the bell's notifications from before are not in the recorder.

## Failures

Errors count for each device a notification reached: a notification whose sending failed is *failed* with Home Assistant's error, and one that failed for some of its devices *partly failed*, with the error at each call that failed. Where the error comes from:

| Where it fails | The error comes from |
|----------------|----------------------|
| An action in an automation or script | The action that raised it, as the automation's or script's trace shows; each notification gets the error of its own step, also when a `repeat` or `parallel` sends the same text several times. |
| A push of the Companion app | What the Companion app logs when a push fails (push server unreachable, an error from it, rate limit), as it does not raise an error then; also when it sends the push through its push server because a [local push](https://companion.home-assistant.io/docs/notifications/notification-local/) went unconfirmed. When `notify.notify` cannot reach a phone at all (it has local push only and is not connected, or the app is just registering again), the error goes to that phone. |
| A member of a notify group | What the group logs for the member that failed. |
| An action called without waiting for it, as the [alert integration](https://www.home-assistant.io/integrations/alert/) does | What Home Assistant logs for the call that failed. |
| An action called from the developer tools, a dashboard or the REST API | Nowhere: the error goes back only to whoever called it, and it leaves no trace to read. |

> [!WARNING]
> Failed pushes of the Companion app and failed members of a notify group are read from what they log at *warning* and above. With their log level set higher (`logger:` in `configuration.yaml`), they stay *sent*.

The Companion app waits 10 seconds for its push server to answer. When the answer comes later, it reports a timeout (it logs it, or raises it when the action or notify entity of one phone was called), although the push server may have passed the push on and the phone shown it. Such a push is *unconfirmed*, not failed:

| Notification | Status |
|--------------|--------|
| Its push timed out | *Unconfirmed*, with a note in place of the error. |
| A group whose members timed out, none failed | *Unconfirmed*, the note at each of those members. |
| A group with a member that failed | *Partly failed*, or *failed* when every member failed; members that timed out show the note. |
| One call to several notify entities that raised the timeout | *Failed*: Home Assistant reports one error for all of them, so another of them may have failed for sure. |

In these examples, each call fails as its second column says:

| Call | What fails | Channel | Under the group | Recipients | Status |
|------|------------|---------|-----------------|------------|--------|
| `notify.mobile_app_sam` | an error | `notify.mobile_app_sam` | – | Sam | *Failed* |
| `notify.family` | an error for Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed) | Alex, Sam | *Partly failed* |
| `notify.family` | an error for both phones | `notify.family` | `notify.mobile_app_alex` (failed), `notify.mobile_app_sam` (failed) | Alex, Sam | *Failed* |
| `notify.notify` | an error for Sam's phone | `notify.notify` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed) | Alex, Sam | *Partly failed* |
| `notify.everyone` | an error for Sam's phone | `notify.everyone` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed) | Alex, Sam | *Partly failed* |
| `notify.family` | a timeout for Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *Unconfirmed* |
| `notify.family` | an error for Alex's phone, a timeout for Sam's | `notify.family` | `notify.mobile_app_alex` (failed), `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *Partly failed* |

An unconfirmed notification fires no `notification_journal_failed` and does not count in *Failed today* or the statistics' *Failed*. A button tapped on it shows that it arrived: its card then says *Answered*.

## Tags

The Companion app replaces a notification on a phone with a newer one of the same `tag`, and `message: clear_notification` with a `tag` removes it. The journal follows that for notifications to the Companion app that are still *sent* or *unconfirmed*:

| On the phones | In the journal |
|---------------|----------------|
| A newer notification with the same tag replaces it | The earlier one is *replaced* on that phone; once no phone it reached shows it, the notification is *replaced*, with the time and the automation, script or user that sent the newer one. Each update of a [live activity](https://companion.home-assistant.io/docs/notifications/live-activities/) replaces the one before in the same way. |
| `clear_notification` with its tag removes it | It is *withdrawn* on that phone; once no phone it reached shows it, the notification is *withdrawn*, with the time and who sent the command. The command itself is recorded only when it also reaches another service, such as a group with a pager or a Telegram chat, which gets it as text. Without a tag it removes nothing on the phone and is recorded as it is. |

A click on the tag of a card shows every notification with that tag, so you can follow what replaced what.

The rules in detail:

- A tag acts on the phones the notification reached, without a phone *Do not record* skips, and a tag a notify group adds for one member acts on that member's phones.
- Under a group, the call to each phone the newer one or the command reaches is marked *replaced* or *withdrawn*. The notification keeps its status while another phone it reached still shows it, and takes the status of what removed it from the last one.
- A failed, partly failed or answered notification keeps its status and the calls under its group theirs; tapping a button removes a notification from the phone anyway.
- Other notify services keep every notification *sent*, tag or not, and a group counts only its phones with the Companion app. They show `clear_notification` as text and record it as it is; through a group, only with them, as the group's phones get it as a command.
- A notification that reaches only skipped channels is not recorded and changes nothing in the journal, also not with a tag. A notification to a group is recorded without its skipped members, so a newer one with the same tag to the other members marks it *replaced*, although the skipped phone still shows it.
- A newer notification or a `clear_notification` that fails after it was sent still counts: the earlier one stays *replaced* or *withdrawn*. A failed `clear_notification` is not recorded, so its error shows nowhere.
- While the first setup imports from the recorder, a notification sent live with a tag cannot replace the older ones the import has not reached yet; those stay *sent*.

Every call in these examples carries the tag `door`. Each row is one call, with what the phones show after it and, for each notification of the example, its status for each of its recipients (the card keeps its status while one phone still shows it):

| Calls | Alex's phone shows | Sam's phone shows | First notification | Second notification |
|-------|--------------------|-------------------|--------------------|---------------------|
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | *Door open* | Alex: *Replaced*, Sam: *Sent* | Alex: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door closed* | *Door closed* | *Door closed* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* |
| `notify.notify` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door closed* | *Door closed* | *Door closed* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* |
| `notify.family` with *Door open*, Sam's phone skipped | *Door open* | *Door open* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | *Door open* | Alex: *Replaced* | Alex: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `clear_notification` through `notify.notify` | nothing | nothing | Alex, Sam: *Withdrawn* | not recorded |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `clear_notification` through `notify.staff` | nothing | *Door open* | Alex: *Withdrawn*, Sam: *Sent* | `notify.pager`: *Sent* |
| `clear_notification` through `notify.family`, nothing sent before | nothing | nothing | not recorded | – |

## What it cannot know

Some of what happens to a notification never reaches Home Assistant, or reaches it in a way that does not say which notification it was. There the journal records what it can see:

| What happens | What the journal shows |
|--------------|------------------------|
| A notify entity is sent a tag, buttons or other data | Nothing of it: notify entities take only a title and a message, so a tag acts only through the phone's action. |
| One call to several notify entities fails for some of them | The notification *failed*, with the first error: Home Assistant reports only that one. |
| An automation's or script's trace is gone before its run ended (it ran more often than its traces are kept) | *Sent*: the error was only in that trace. |
| A run is stopped while its notify call runs (`mode: restart`, `script.turn_off`) | *Sent*: whether it went out is unknown. |
| A user who may not control a notify entity calls `notify.send_message` on it | *Sent*, or *failed* with the error in an automation: Home Assistant refuses the call after it was announced. |
| `notify.notify` gets a `target` that names no phone | The phones its other targets name: Home Assistant stops at the target it does not know. |
| Two phones whose names give the same action (`Alex Phone` and `Alex-Phone`) | `notify.notify` reaches both, the journal lists the one the action belongs to. |
| A critical notification on iOS, then a newer one or `clear_notification` with its tag | *Replaced* or *withdrawn*, although iOS keeps a critical notification and clears only the latest of a tag. |
| The phone removes a notification by itself: after its `timeout`, when it is tapped (unless `sticky`), snoozed or swiped away, or the app is removed | Its status stays as it was. |
| Another notify integration set up without a name provides `notify.notify` instead of the Companion app | That integration's action; only when the journal cannot tell which one provides it, the Companion app's phones. |
| A command to the Companion app with a value it does not accept, which the phone then shows as a notification | Nothing: commands are not recorded. |

## What it does not record

| Sent | Not recorded |
|------|--------------|
| Outside Home Assistant | Notifications sent outside Home Assistant, such as directly by an app or a cloud service. |
| Other ways of speaking | `media_player.play_media` with `announce`, `assist_satellite.start_conversation` and `ask_question`, the older `tts.*_say` actions, and spoken announcements without text (a sound only). |
| Commands to the Companion app | `clear_badge`, `request_location_update`, `remove_channel`, `update_widgets`, the `command_…` and `kiosk_…` commands and the like, and `clear_notification` with a tag (see [Tags](#tags)). A command to a group that also reaches another service is recorded, as that service gets it as text. |
| Telegram | Photos, videos and files without a caption, locations, stickers, media groups, and edits of messages already sent. |
| Before the setup | Anything beyond what the recorder still held then, and the bell's notifications from before. |

---

[← Automations](automations.md) · [Documentation](README.md) · [Privacy →](privacy.md)
