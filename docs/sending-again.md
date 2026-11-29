# Sending again

Administrators send a notification again from its card with one button. For a notification sent through a notify action, *Send again* sends it as it was, and its menu ▾ also offers *Send to others …*; for one that failed, the button is red and sends it only to what failed. Any other notification, such as one under the bell or a spoken announcement, has *Send to …*. Each send is recorded as a new notification that points to the one it repeats.

Every way of sending asks once before anything goes out: the card for *Send again*, the dialog's second step for *Send to …*.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/send-menu-nordic-dark.png">
  <img src="screenshots/send-menu-nordic-light.png" alt="The menu of Send again on a card" width="720">
</picture>

## Send again

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/send-confirm-nordic-dark.png">
  <img src="screenshots/send-confirm-nordic-light.png" alt="The question in the card before a notification is sent again" width="720">
</picture>

*Send again*, or *To the same recipients* in its menu, calls the same action with the same text and data, buttons and tag included. A notification that failed in whole or in part goes only to what failed: for a group only to the members that failed, with what the group adds to their calls. Notify entities (`notify.send_message`) take text only, so they get title and message again. A command to the Companion app (`clear_notification`, `request_location_update` and the like) is sent again only when it failed. Notify entities removed since are left out. It goes out once you confirm the question in the card, *Send it again to the same recipients?* or, for a failed one, *Send it again to what failed?*, and is recorded as a new notification by hand that says it was sent again from an earlier one; when the action fails again, that one is marked failed.

The status filter on *Failed*: a group notification that reached one phone and not the other, with the error at the member that failed and the red *Send again* for administrators.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/failed-nordic-dark.png">
  <img src="screenshots/failed-nordic-light.png" alt="A partly failed notification" width="720">
</picture>

## Send to others

*Send to others …* in the menu of *Send again*, or *Send to …* on a card without it, opens a dialog for administrators to send the notification to recipients they pick, several at once. The recipients it went to first are marked *Original*, and the search narrows the list. *Next* shows what each one receives, and the notification goes out only after *Send to … recipients* there:

| Recipient | Receives |
|--------|----------|
| The Companion app on a phone (`notify.mobile_app_…`), named like the phone's device in Home Assistant; the phone's notify entity is not listed again | title, message, image, buttons and tag when the notification went through the Companion app, else title and message |
| Notify entities and other notify actions | title and message |
| Media players, through `tts.speak` with a text-to-speech service to choose | the message, spoken |
| Voice satellites, through `assist_satellite.announce` | the message, announced |

A notification the Companion app spoke (`message: TTS`) goes out as its text; a command to the Companion app (`clear_notification`, `request_location_update` and the like) is not sent again. All recipients are sent to at once; when some fail, the dialog keeps only those, with their errors, to try again. Every send is recorded like *Send again*, except to a recipient the journal does not record (*Do not record* in the [configuration](configuration.md)).

Sending a notification again to a phone and a kitchen speaker, with what each recipient receives:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/send-nordic-dark.png">
  <img src="screenshots/send-nordic-light.png" alt="Send to dialog" width="720">
</picture>
