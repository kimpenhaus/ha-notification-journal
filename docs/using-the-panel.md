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

The timeline: a notification shows its picture, the buttons and who tapped them; below it, what a phone spoke aloud.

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
| Top | Where it came from, its status and the time. |
| Middle | The title and the message, then what it carried: media, buttons and answers. |
| *Details* | Closed at first, one card at a time; beside it, what went wrong on how many devices. Open, it shows *Delivery*, *Tag* and *Technical*. |
| Bottom | The button to send it again (see [Sending again](sending-again.md)). Users who are no administrators see it greyed out, and so does everyone while selecting, so every card looks the same. |

In detail:

| What | How the card shows it |
|------|-----------------------|
| **Where it came from** | The automation or script that sent it, with a link to the exact trace of that run (an automation without `id` keeps none), the user who sent it by hand, or the custom integration that sent it from its own code. |
| **The message** | A notification under the bell as Home Assistant shows it there: in full, with its links, pictures, lists, tables and sections to unfold. Any other as the text it was sent as, its first lines until *Details* are open. |
| **Delivery** | Where it went, under *Details*: a notify group as a tree, each group a level with the calls it made and the people they reached, down to the devices; without a group the devices or recipients. A device shows the people it reached, else its name; pointing at it shows its action or entity ID. When its devices are in different states, each shows its own, and the error or note at the device it belongs to: see [Status](#status). |
| **The answers** | The buttons of an actionable notification in the Companion app, which one was tapped, by whom and when, and the text typed into a reply button. Everyone sees their own answers; administrators see all. |
| **The media** | An image as a preview that opens in an overlay; a video with its image or first frame as a preview that plays in the card; audio as a link. Images that are gone fall back to a link. |
| **The tag** | Under *Details*, the Companion app's tag as a chip; a click shows all notifications with that tag, so you can follow what replaced what. Below it, a line such as *Replaced 01:24 PM by Street camera: vehicle*: the time a newer notification with the same tag replaced it on all its phones or `clear_notification` withdrew it, and which automation, script or user did; users who are no administrators see only the time (see [Who sees what](privacy.md#who-sees-what)). The line is left out when the chip of the newer notification that did it last stands below (next row). When it happened on some of its phones only, the devices say so. See [Tags](how-it-records.md#tags). |
| **What replaced what** | Under the tag, a chip for each earlier notification this one replaced or withdrew and each newer one that replaced or withdrew it, with its title and time: an arrow to the left for an earlier one, to the right for a newer one, beside the icon of *Replaced* or *Withdrawn*; pointing at it says it in words, for example *Replaced by “Car outside” at 01:24 PM*. A click scrolls to that card, opens its details and highlights it for a moment; when it is not in the list, the filters are cleared and it is loaded. You see only the ones you may see, and only within the list you are in: in *Archive* the archived ones, else the others. |
| **What failed** | Beside *Details* while they are closed, how many of its devices failed or are unconfirmed, for example *1 of 2 devices failed*; open, Home Assistant's error at each device that failed. A push the push server did not confirm in time shows a note in place of the error, grey once a newer notification replaced it. Administrators send it again; see [Sending again](sending-again.md). |
| **Technical** | Under *Details*: when it was sent, the source, the IDs, and the data it was sent with, which *Show data* opens with its parts in colour. |

A notification under the bell with a table and a section unfolded by a click on *Plan by time*:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/formatted-default-light.png">
  <img src="screenshots/formatted-default-dark.png" alt="A card with a table of the expected energy and, below it, the unfolded section Plan by time with a second table" width="720">
</picture>

> [!NOTE]
> Of the pictures in a text, the card shows those from the web, from `/local/` and those uploaded to Home Assistant; one that is gone shows as a link, any other as its description. Of the HTML in a text, the card shows sections (`<details>`), line breaks and simple formatting such as `<b>`, `<i>` or `<sub>`; any other stays text.

A notification to the notify group *family* with its details open: *Delivery* shows whom the group reached, and below its tag, when and by which automation `clear_notification` withdrew it from the phones:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/withdrawn-default-light.png">
  <img src="screenshots/withdrawn-default-dark.png" alt="A card with its details open: the group family with Alex's and Sam's phones, the tag doorbell and the line Withdrawn 03:03 PM by Doorbell: door opened" width="720">
</picture>

A click on the chip *Car outside* that points to the left expanded *Yesterday*, opened the details of the card it replaced and highlights it; under its tag, its chip points to the right, to what replaced it:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/replaced-default-light.png">
  <img src="screenshots/replaced-default-dark.png" alt="A card highlighted after a jump from the notification that replaced it" width="720">
</picture>

## Hidden texts

Codes and passwords in a notification show as ••••, for everyone: the values in your `secrets.yaml` and the texts you name in the [options](configuration.md#hidden-texts). A click on the dots shows all of them on that card, the next click hides them again; so does a change to the notification or loading the panel again.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/hidden-default-light.png">
  <img src="screenshots/hidden-default-dark.png" alt="A card with a door code shown as four dots in a field with an eye" width="720">
</picture>

| What | Hidden texts |
|------|--------------|
| Title, message, data, errors and answers | Hidden, also in the chips that link to another notification. A tag, the action of a button, the notification ID and the recipients stay shown. |
| A picture or video whose address holds one | Loads only once the text is shown; until then the card shows the dots for it. |
| A link whose address holds one | Opens only once the text is shown; the dots stand beside the link's text. |
| [Export](#export) | Stay hidden in the file. |
| [Search](#search-and-filters) | Found as they were sent. |
| [Sending again](sending-again.md) | Sent as they are. |

> [!IMPORTANT]
> This keeps a code from a passing look, on a wall tablet or a screenshot, and is no access control: whoever sees a notification can show its hidden texts. See [Privacy](privacy.md#what-the-panel-hides).

## Status

A card shows its status as an icon beside the time; pointing at it shows the status in words. The colour says how sure it is: grey for the usual case, orange when it is unsure, red when something failed, green when someone answered it, blue while it is open under the bell. The card says it in words too, as on a phone, where there is nothing to point at: the line beside *Details*, and in the details the error, the note on an unconfirmed push, and when and by what it was replaced or withdrawn (by what for administrators only, when its tag did it). When the chip of the newer notification that replaced or withdrew it last stands under the tag, that chip takes the note's place: it shows that notification's title (or its text, such as `clear_notification`) and time, and pointing at it says *Replaced* or *Withdrawn* in words. The time it was dismissed and the answer show below the message.

| Icon | Status | Meaning |
|------|--------|---------|
| grey check mark | *Sent* | Home Assistant sent the notification. The Companion app does not report delivery, so *sent* is as far as Home Assistant knows. |
| bell, blue | *Open* | A notification under the bell that is still there. |
| bell with a check mark, grey | *Dismissed* | Removed from the bell, with the time and who did it. |
| two arrows, grey | *Replaced* | Home Assistant replaced it under the bell with a newer one of the same ID, or a newer notification with the same tag replaced it on each of its phones (see [Tags](how-it-records.md#tags)). |
| cross in a circle, grey | *Withdrawn* | `clear_notification` with its tag removed it from each of its phones (see [Tags](how-it-records.md#tags)). |
| exclamation mark in a circle, red | *Failed* | Sending failed, with Home Assistant's error; see [Failures](how-it-records.md#failures) for where the error comes from. |
| question mark in a circle, orange | *Unconfirmed* | The Companion app's push server did not confirm a push within 10 seconds, for the notification or every device of its group. The push may have arrived anyway; see [Failures](how-it-records.md#failures). |
| branching arrow: red with a failed device, else orange with an unconfirmed one, else grey | *By device* | Its devices are in different states, sent, unconfirmed, failed, answered, or replaced or withdrawn by a tag on some of its phones: those of its group, or the notify entities a call to several reached, one of them unavailable for example. Each device then shows its own state under *Delivery*, and only then, as an icon whose state pointing at it says. Pointing at the arrow says how many devices are in each state. A call that ended other than its device, as one of two calls to a phone that failed, shows its own icon too. A device the group reached twice counts once, with the best of its calls. The error is shown at each failed member; with a failed device it counts as failed. |
| speech bubble, green | *Answered* | Someone tapped one of its buttons in the Companion app, and none of its devices failed or is unconfirmed. Their devices are *answered*; with a failed or unconfirmed device it is *By device*, see [Failures](how-it-records.md#failures). |

The filter on *Unconfirmed*: a group whose push to one phone went unconfirmed, *By device* in orange with the count beside *Details*, and a notification with its details open and the note in place of the error:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/unconfirmed-default-light.png">
  <img src="screenshots/unconfirmed-default-dark.png" alt="A group by device with an unconfirmed phone and an unconfirmed notification with its note" width="720">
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

The tab *Archive* shows them again, where *Select* and *Restore …* bring them back. The panel shows the change at once in your other open windows and on your other devices.

> [!NOTE]
> The archive is per person: others keep seeing what you archived.

Two notifications selected to archive:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/select-default-light.png">
  <img src="screenshots/select-default-dark.png" alt="Two notifications selected to archive" width="720">
</picture>

## Export

The menu ⋮ saves the list as filtered, for evidence of alarm or care notifications, a sample for a bug report, or records kept beyond the retention. Everyone exports what they may see; [hidden texts](#hidden-texts) stay hidden.

| Menu item | File |
|-----------|------|
| *Export as CSV file* | One row per notification, separated by semicolons where your number format writes decimals with a comma, so a spreadsheet opens it in columns. |
| *Export as JSON file* | Every field. |

## Languages

The panel, the setup and the options speak the language set in your Home Assistant profile, so everyone in the household can use their own:

| Language | Code |
|----------|------|
| Brazilian Portuguese | `pt-BR` |
| Dutch | `nl` |
| English | `en` |
| French | `fr` |
| German | `de` |
| Italian | `it` |
| Polish | `pl` |
| Portuguese | `pt` |
| Spanish | `es` |
| Swedish | `sv` |

A regional variant, such as Latin American Spanish, shows the panel in its main language; any other language shows English. The notifications themselves stay as they were sent.

> [!TIP]
> Yours is missing, or a text reads oddly? [Help translate](../CONTRIBUTING.md#translations), no code needed.

## During a backup

While Home Assistant creates a [backup](https://www.home-assistant.io/integrations/backup/), the journal records nothing new, so the backup gets a consistent database. Once the backup is done, after 30 minutes at the latest, it catches up on what was sent meanwhile:

| What | During the backup |
|------|-------------------|
| The list, search, statistics and export | As the journal was when the backup started. |
| New notifications, status changes, failures and answers | Show once the backup is done, at the time they happened. |
| *Archive …* and *Restore …* | Take effect once the backup is done; until then the cards stay where they are, still selected. |
| *Send again*, *Send to others …* and *Send to …* | Send right away, as the card shows the notification; what they send shows once the backup is done. |

---

[← Configuration](configuration.md) · [Documentation](README.md) · [Sending again →](sending-again.md)
