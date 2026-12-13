# Sending again

Administrators send a notification again from its card with one button; other users see it greyed out. Each send is recorded as a new notification that points to the one it repeats.

| On the card | Shown for | Sends it |
|-------------|-----------|----------|
| *Send again* | A notification sent through a notify action | As it was, to the same recipients. |
| *Send again* in red | A notify notification that failed in whole or in part | Only to what failed. |
| *Send again* on an unconfirmed notification | A notify notification the push server did not confirm | Only to what went unconfirmed. |
| *Send to others …* in the menu ▾ of *Send again* | A notification sent through a notify action | To the recipients you pick. |
| *Send to …* | Any other notification, such as one under the bell or a spoken announcement | To the recipients you pick. |

> [!IMPORTANT]
> Every way of sending asks once before anything goes out: the card for *Send again*, the dialog's second step for *Send to …*.

The menu ▾ of *Send again*:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/send-menu-default-light.png">
  <img src="screenshots/send-menu-default-dark.png" alt="The menu of Send again on a card" width="720">
</picture>

> [!NOTE]
> While Home Assistant creates a backup, *Send again*, *Send to others …* and *Send to …* still send right away, going by what the card shows. What they send shows once the backup is done; see [During a backup](using-the-panel.md#during-a-backup).

## Send again

1. Choose *Send again*, or *To the same recipients* in its menu ▾.
2. Choose *Send* in the question the card asks: *Send it again to the same recipients?*, for a failed notification *Send it again to what failed?*, and for an unconfirmed one *It may have arrived already. Send it again anyway?*.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/send-confirm-default-light.png">
  <img src="screenshots/send-confirm-default-dark.png" alt="The question in the card before a notification is sent again" width="720">
</picture>

It calls the same action with the same text and data, buttons and tag included:

| Sent before to | Gets |
|----------------|------|
| A notify action | The same call again. |
| A group that failed in part | A call only to the members that failed, with what the group adds to their calls; members that went unconfirmed get nothing. |
| A group whose members went unconfirmed, none failed | A call only to those members, in the same way. |
| A notify entity (`notify.send_message`) | Title and message again, as it takes text only. |
| A notify entity removed since | Nothing: it is left out. |
| A command to the Companion app (`clear_notification`, `request_location_update` and the like) | The command again only when it failed, not when it went unconfirmed. |

The new notification is recorded as one sent by hand that says it was sent again from an earlier one; when the action fails again, that one is marked failed, or *unconfirmed* when the push server did not confirm it in time.

The status filter on *Failed*: a group notification that reached one phone and not the other, its details open with the error at the phone that failed, and the red *Send again*; below it a notification that failed as a whole, its details closed.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/failed-default-light.png">
  <img src="screenshots/failed-default-dark.png" alt="A group notification that failed on one phone" width="720">
</picture>

## Send to others

1. Choose *Send to others …* in the menu ▾ of *Send again*, or *Send to …* on a card without it.
2. Pick the recipients, several at once. The recipients it went to first are marked *Original*, and *Search recipients* narrows the list.
3. Choose *Next*: it shows what each recipient receives.
4. Choose *Send to … recipients*.

Every recipient stands in the section of its kind (*Companion app*, *Notification services*, …), which says what it receives:

| Recipient | Receives |
|-----------|----------|
| The Companion app on a phone (`notify.mobile_app_…`), named like the phone's device in Home Assistant; the phone's notify entity is not listed again | Title, message, image, buttons and tag when the notification went through the Companion app, else title and message. |
| Notify entities and other notify actions | Title and message. |
| Media players, through `tts.speak` with a text-to-speech service to choose | The message, spoken. |
| Voice satellites, through `assist_satellite.announce` | The message, announced. |

- A notification the Companion app spoke (`message: TTS`) goes out as its text.
- A command to the Companion app (`clear_notification`, `request_location_update` and the like) is not sent again.
- All recipients are sent to at once. When some fail, the dialog keeps only those, with their errors, to try again.
- Every send is recorded like *Send again*, except to a recipient the journal does not record (*Do not record* in the [configuration](configuration.md)).

### Groups

A notify group or notify group entity lists the recipients it sends to below it, and the groups within it with theirs; those recipients also stand in their own section.

- Below a group, a recipient that receives something other than the group's section says what it receives when picked on its own, as a phone below a notify group does for a notification that went through the Companion app.
- Choosing a group ticks its recipients and greys them out, wherever they stand: they get it through the group and cannot be picked on their own as well. One picked before is no longer picked.
- *Search recipients* shows a recipient it finds with the groups above it, and a group it finds with all below it.
- When the notification went through a group that still exists, *Original* marks the group, not the recipients it sends to; a recipient that has left the group since is marked on its own, and once the group is gone, its recipients are.
- The Companion app's own action (usually `notify.notify`) is not listed: pick the phones. Below a notify group that sends to it, the phones it reaches from there stand in its place, and a notification it sent marks the phones it reached.

Sending a notification again to a notify group and a kitchen speaker; the group's phones are ticked and greyed out in *Companion app* and below the group, where they say what they receive:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/send-default-light.png">
  <img src="screenshots/send-default-dark.png" alt="Send to dialog with a notify group chosen" width="720">
</picture>

> [!NOTE]
> A recipient in two groups you choose gets the notification from each.

---

[← Using the panel](using-the-panel.md) · [Documentation](README.md) · [Statistics →](statistics.md)
