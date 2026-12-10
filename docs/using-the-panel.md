# Using the panel

The panel *Notification Journal* in the sidebar lists every notification your home sent. It updates while it is open, and catches up on what it missed while its connection was down.

## The toolbar

The chart button opens the [statistics](statistics.md). The menu ⋮ holds the rest:

| Menu item | What it does |
|-----------|--------------|
| *Select* | Picks notifications to archive, or in the tab *Archive* to restore; see [Archive](#archive). |
| *Collapse all*, *Expand all* | Folds or unfolds every day or group at once. |
| *Export as CSV file*, *Export as JSON file* | Saves the list as filtered; see [Export](#export). |
| *Help* | Opens these pages. |

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/menu-default-light.png">
  <img src="screenshots/menu-default-dark.png" alt="The menu of the toolbar" width="720">
</picture>

## Timeline and automations

Two views show the same notifications:

| View | Lists |
|------|-------|
| *Timeline* | Every day with its number of notifications. It opens with only the newest day expanded; a day's notifications load when it opens. |
| *Automations* | Each automation, script or integration with its notifications. |

Both sort *Newest first* or oldest first, and every day and group can be folded. With a filter set, every day is expanded and the list loads page by page.

The timeline: a notification shows its picture, the buttons and who tapped them, and whom a group reached. Below it, what a phone spoke aloud, and a notification withdrawn from the phones by its tag.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/timeline-default-light.png">
  <img src="screenshots/timeline-default-dark.png" alt="Timeline" width="720">
</picture>

Grouped by automation, folded or open:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/automations-default-light.png">
  <img src="screenshots/automations-default-dark.png" alt="Grouped by automation" width="720">
</picture>

## What a card shows

| Part | Shows |
|------|-------|
| Top | Where it came from and whom it reached, its status and the time. |
| Middle | The title and the message, then what it carried: media, buttons and answers, errors. |
| Bottom | Its tag, *Details* and, for administrators, the button to send it again (see [Sending again](sending-again.md)). |

In detail:

| What | How the card shows it |
|------|-----------------------|
| **Where it came from** | The automation or script that sent it, with a link to the exact trace of that run, the user who sent it by hand, or the custom integration that sent it from its own code. |
| **Whom it reached** | Notify groups are resolved into the people and devices behind them; a person's current name and picture are shown, and automations, scripts and integrations appear under their current name. |
| **The answers** | The buttons of an actionable notification in the Companion app, which one was tapped, by whom and when, and the text typed into a reply button. Everyone sees their own answers; administrators see all. |
| **The media** | An image as a preview that opens in an overlay; a video with its image or first frame as a preview that plays in the card; audio as a link. Images that are gone fall back to a link. |
| **The tag** | The Companion app's tag as a chip; a click shows all notifications with that tag, so you can follow what replaced what. A newer notification with the same tag marks the one it replaced on the phone, `clear_notification` the one it withdrew; see [Tags](how-it-records.md#tags). |
| **What failed** | Home Assistant's error for a notification whose sending failed, and for a group, or a call to several notify entities, that failed in part how many of its devices failed, with the error at each member of a group. A push the push server did not confirm in time shows a note in place of the error. Administrators send it again; see [Sending again](sending-again.md). |

## Status

A card shows its status as an icon beside the time; pointing at it shows the status in words. The colour says how sure it is: grey for the usual case, orange when it is unsure, red when something failed, green when someone answered it, blue while it is open under the bell or when its devices differ without any failed or unconfirmed. The lines of the card say it in words too, as on a phone, where there is nothing to point at: the error, the note on an unconfirmed push, when and by what it was replaced, withdrawn or dismissed, and the answer.

| Icon | Status | Meaning |
|------|--------|---------|
| grey check mark | *Sent* | Home Assistant sent the notification. The Companion app does not report delivery, so *sent* is as far as Home Assistant knows. |
| bell, blue | *Open* | A notification under the bell that is still there. |
| bell with a check mark, grey | *Dismissed* | Removed from the bell, with the time and who did it. |
| two arrows, grey | *Replaced* | Home Assistant replaced it under the bell with a newer one of the same ID, or a newer notification with the same tag replaced it on each of its phones (see [Tags](how-it-records.md#tags)). |
| cross in a circle, grey | *Withdrawn* | `clear_notification` with its tag removed it from each of its phones (see [Tags](how-it-records.md#tags)). |
| exclamation mark in a circle, red | *Failed* | Sending failed, with Home Assistant's error; see [Failures](how-it-records.md#failures) for where the error comes from. |
| question mark in a circle, orange | *Unconfirmed* | The Companion app's push server did not confirm a push within 10 seconds, for the notification or every device of its group. The push may have arrived anyway; see [Failures](how-it-records.md#failures). |
| the icons of its devices' states, each with a count: red with a failed device, else orange with an unconfirmed one, else blue | *Mixed* | Its devices are in different states, sent, unconfirmed, failed, or replaced or withdrawn by a tag on some of its phones: those of its group, or the notify entities a call to several reached, one of them unavailable for example; for example ✓ 1 and the red exclamation mark 1. A device the group reached twice counts once, with the best of its calls. The error is shown at each failed member; with a failed device it counts as failed. |
| speech bubble, green | *Answered* | Someone tapped one of its buttons in the Companion app, whatever has happened on its devices since. |

The filter on *Unconfirmed*: a group whose push to one phone went unconfirmed, *Mixed* in orange, and a notification with the note in place of the error:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/unconfirmed-default-light.png">
  <img src="screenshots/unconfirmed-default-dark.png" alt="A mixed group with an unconfirmed phone and an unconfirmed notification with its note" width="720">
</picture>

## Search and filters

| Control | Finds |
|---------|-------|
| *Search notifications* | Full text in the title, message, recipients and origin. |
| *Every status* | *Failed*: failed in whole or in part. *Unconfirmed*: not confirmed by the push server, nothing failed. *Answered*: someone tapped a button; a user who sees only their own notifications gets those they answered. The other statuses show on the cards, beside the time. |
| *Every origin* | The notifications of one automation, script or integration, those *Sent by hand*, Home Assistant's own, or those of unknown origin. |
| *Any time* | The notifications of a period. |
| The tag on a card | Every notification with that tag. |

## Archive

Archiving moves notifications out of your view, as in Home Assistant's own lists:

1. Open the menu ⋮ and choose *Select*.
2. Tap the cards to archive, or the circle beside a day for all of its notifications.
3. Choose *Archive …*, which names how many you picked.

The tab *Archive* shows them again, where *Select* and *Restore …* bring them back.

> [!NOTE]
> The archive is per person: others keep seeing what you archived.

Two notifications selected to archive:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/select-default-light.png">
  <img src="screenshots/select-default-dark.png" alt="Two notifications selected to archive" width="720">
</picture>

## Export

The menu ⋮ saves the list as filtered, for evidence of alarm or care notifications, a sample for a bug report, or records kept beyond the retention. Everyone exports what they may see.

| Menu item | File |
|-----------|------|
| *Export as CSV file* | One row per notification, separated by semicolons where your number format writes decimals with a comma, so a spreadsheet opens it in columns. |
| *Export as JSON file* | Every field. |

---

[← Configuration](configuration.md) · [Documentation](README.md) · [Sending again →](sending-again.md)
