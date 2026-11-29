# Using the panel

The panel *Notification Journal* in the sidebar lists every notification your home sent. It updates while it is open, and catches up on what it missed while its connection was down.

## Timeline and automations

Two views: a timeline by day, or grouped by automation; both sorted newest or oldest first, every day and group can be folded. The timeline lists every day with its number of notifications and opens with only the newest one expanded; a day's notifications load when it opens. With a filter set, every day is expanded and the list loads page by page.

Every day with its notifications; a notification shows its picture, the buttons and who tapped them, and whom a group reached. Below it, what a phone spoke aloud, and a notification withdrawn from the phones by its tag.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/timeline-nordic-dark.png">
  <img src="screenshots/timeline-nordic-light.png" alt="Timeline" width="720">
</picture>

Grouped by automation: each automation, script or integration with its notifications, folded or open.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/automations-nordic-dark.png">
  <img src="screenshots/automations-nordic-light.png" alt="Grouped by automation" width="720">
</picture>

## What a card shows

At the top of a card: where it came from and whom it reached, its status and the time. Below them the title and the message, then what it carried, and at the bottom its tag, *Details* and, for administrators, the button to send it again (see [Sending again](sending-again.md)).

- **Where it came from**: the automation or script that sent it, with a link to the exact trace of that run, the user who sent it by hand, or the custom integration that sent it from its own code.
- **Whom it reached**: notify groups are resolved into the people and devices behind them; a person's current name and picture are shown, and automations, scripts and integrations appear under their current name.
- **The answers**: the buttons of an actionable notification in the Companion app, which one was tapped, by whom and when, and the text typed into a reply button. Everyone sees their own answers; administrators see all.
- **The media**: an image sent with a notification as a preview that opens in an overlay, a video with its image or first frame as a preview that plays in the card, audio as a link. Images that are gone fall back to a link.
- **The tag**: the Companion app's tag of a notification as a chip; a click shows all notifications with that tag, so you can follow what replaced what. A newer notification with the same tag marks the one it replaced on the phone, `clear_notification` the one it withdrew; see [Tags](how-it-records.md#tags).
- **What failed**: a notification whose sending failed, with Home Assistant's error, and a group that failed in part, with the error at each member that failed. Administrators send it again; see [Sending again](sending-again.md).

## Status

A card shows its status beside the time; one that was simply sent shows none:

| Status | Meaning |
|--------|---------|
| Sent | Home Assistant sent the notification; the card shows no status then. The Companion app does not report delivery, so *sent* is as far as Home Assistant knows. |
| Open | A notification under the bell that is still there. |
| Dismissed | Removed from the bell, with the time and who did it. |
| Replaced | Home Assistant replaced it under the bell with a newer one of the same ID, or a newer notification with the same tag replaced it on the phones (see [Tags](how-it-records.md#tags)). |
| Withdrawn | `clear_notification` with its tag removed it from the phones (see [Tags](how-it-records.md#tags)). |
| Failed | Sending failed, with Home Assistant's error: an action that raised it inside an automation or script (as its trace shows), or what the Companion app logs when a push fails (push server unreachable, timeout, rate limit), as it does not raise an error then. An action called from the developer tools that raises leaves no trace to read. |
| Partly failed | A group whose members failed in part; the error is shown at each failed member. |
| Answered | Someone tapped one of its buttons in the Companion app. |

## Search and filters

Full-text search over title, message, recipients and origin; filters for failed or answered notifications, origin, period and tag.

The status filter offers what you look for: *Failed* (failed in whole or in part) and *Answered* (someone tapped a button; a user who sees only their own notifications gets those they answered). The other statuses show on the cards, beside the time.

## Archive

*Select* in the menu ⋮ of the toolbar lets you pick notifications: tap a card, or the circle beside a day for all of its notifications. *Archive* then moves them out of your view, as in Home Assistant's own lists; the tab *Archive* shows them again, where *Restore* brings them back. The archive is per person, others keep seeing them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/select-nordic-dark.png">
  <img src="screenshots/select-nordic-light.png" alt="Two notifications selected to archive" width="720">
</picture>

## Export

*Export as CSV file* and *Export as JSON file* in the menu ⋮ save the list as filtered, as a CSV file with one row per notification (separated by semicolons where your number format writes decimals with a comma, so a spreadsheet opens it in columns) or as JSON with every field: evidence of alarm or care notifications, a sample for a bug report, records kept beyond the retention. Everyone exports what they may see.

The menu ⋮ also folds or unfolds every day or group at once, and *Help* opens these pages:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/menu-nordic-dark.png">
  <img src="screenshots/menu-nordic-light.png" alt="The menu of the toolbar" width="720">
</picture>
