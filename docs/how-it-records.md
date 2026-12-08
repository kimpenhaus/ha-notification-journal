# How it records

Notification Journal records what your home sends as it goes out, without changing a single automation. This page is the reference for what it records from each source and how it follows what happens to a notification afterwards.

## Sources

| Source | What it records |
|--------|-----------------|
| **Notify actions** | The Companion app, notify groups (also a group entity among several targets of `notify.send_message`), notify entities and every other notify integration; what the Companion app speaks on Android (`message: TTS`) with the spoken text. The Companion app's `notify.notify`, called directly, counts as a group of every phone it reaches, or of those its `target` names, so each phone has its own error, tag and recipients; as a member of a notify group it stays one member. |
| **The bell** | Home Assistant's own notifications under the bell in the sidebar (discovered devices, failed logins, `persistent_notification.create`), including when and by whom they were dismissed. |
| **Spoken announcements** | Announcements with text: `tts.speak` on media players and `assist_satellite.announce` on voice satellites. |
| **Telegram** | Messages, captioned photos, videos and files, and polls sent with the Telegram bot's own actions, named after the chats. |

Each source can be turned off in the [configuration](configuration.md); *Do not record* skips single channels of any source. A notify call to a group or to several targets is recorded without the skipped ones, neither as recipients nor as calls of the group, and not at all only when nothing else is left.

## Import from the recorder

On first setup it imports what Home Assistant's [recorder](https://www.home-assistant.io/integrations/recorder/) still holds (10 days by default): notify calls, spoken announcements, Telegram messages and the answers to buttons.

> [!NOTE]
> The automation or script that sent them comes from the recorded context. A notification an integration sent shows as unknown, and the bell's notifications from before are not in the recorder.

## Failures

A notification whose sending failed is marked *failed* with Home Assistant's error, and a group that failed in part *partly failed*, with the error at each member that failed. Where the error comes from:

| Where it fails | The error comes from |
|----------------|----------------------|
| An action in an automation or script | The action that raised it, as the automation's or script's trace shows. |
| A push of the Companion app | What the Companion app logs when a push fails (push server unreachable, an error from it, rate limit), as it does not raise an error then. |
| An action called from the developer tools | Nowhere: it leaves no trace to read. |

> [!WARNING]
> Failed pushes of the Companion app are read from what it logs at *warning* and above. With its log level set higher (`logger:` in `configuration.yaml`), they stay *sent*.

The Companion app waits 10 seconds for its push server to answer. When the answer comes later, it reports a timeout (it logs it, or raises it when the action or notify entity of one phone was called), although the push server may have passed the push on and the phone shown it. Such a push is *unconfirmed*, not failed:

| Notification | Status |
|--------------|--------|
| Its push timed out | *Unconfirmed*, with a note in place of the error. |
| A group whose members timed out, none failed | *Unconfirmed*, the note at each of those members. |
| A group with a member that failed | *Partly failed*, or *failed* when every member failed; members that timed out show the note. |
| One call to several notify entities that raised the timeout | *Failed*: Home Assistant reports one error for all of them, so another of them may have failed for sure. |

An unconfirmed notification fires no `notification_journal_failed` and does not count in *Failed today* or the statistics' *Failed*. A button tapped on it shows that it arrived: its card then says *Answered*.

## Tags

The Companion app replaces a notification on a phone with a newer one of the same `tag`, and `message: clear_notification` with a `tag` removes it. The journal follows that for notifications to the Companion app that are still *sent* or *unconfirmed*:

| On the phones | In the journal |
|---------------|----------------|
| A newer notification with the same tag replaces it | The earlier one is *replaced*, with the time and the automation, script or user that sent the newer one. |
| `clear_notification` with its tag removes it | It is *withdrawn*, with the time and who sent the command. The command itself is recorded only when it also reaches another service, such as a group with a Telegram chat, which gets it as text. Without a tag it removes nothing on the phone and is recorded as it is. |

A click on the tag of a card shows every notification with that tag, so you can follow what replaced what.

The rules in detail:

- Only when every phone the earlier notification reached is among those the newer one or the command reaches: a notification to a group keeps its status when only one member's phone gets the newer one, as it is still shown on the others.
- A failed, partly failed or answered notification keeps its status; tapping a button removes a notification from the phone anyway.
- Other notify services keep every notification *sent*, tag or not, and record `clear_notification` as it is; a group counts only its phones with the Companion app.
- A notification that reaches only excluded actions or entities changes nothing in the journal, also not with a tag. A notification to a group is recorded without its excluded members, so a newer one with the same tag to the other members marks it *replaced*, although the excluded phone still shows it.
- A newer notification or a `clear_notification` that fails after it was sent still counts: the earlier one stays *replaced* or *withdrawn*. A failed `clear_notification` is not recorded, so its error shows nowhere.
- While the first setup imports from the recorder, a notification sent live with a tag cannot replace the older ones the import has not reached yet; those stay *sent*.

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
