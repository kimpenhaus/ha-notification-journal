# Sending again

Administrators can send a notification again from its card: a failed one to what failed, or any one to the targets they pick. Each send is recorded as a new notification that points to the one it repeats.

## Send again

Administrators can send a failed or partly failed notification again with *Send again*: Home Assistant calls the same action with the same text and data, buttons and tag included, for a group only to the members that failed, with what the group adds to their calls. Notify entities (`notify.send_message`) take text only, so they get title and message again. It is recorded as a new notification by hand that says it repeats a failed one; when the action fails again, that one is marked failed.

The status filter on *Failed*: a group notification that reached one phone and not the other, with the error at the member that failed and *Send again* for administrators.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/failed-nordic-dark.png">
  <img src="screenshots/failed-nordic-light.png" alt="A partly failed notification" width="720">
</picture>

## Send to …

*Send to …* on any card opens a dialog for administrators to send the notification again to targets they pick, several at once, after asking once more:

| Target | Receives |
|--------|----------|
| The Companion app on a phone (`notify.mobile_app_…`), named like the phone's device in Home Assistant; the phone's notify entity is not listed again | title, message, image, buttons and tag when the notification went through the Companion app, else title and message |
| Notify entities and other notify actions | title and message |
| Media players, through `tts.speak` with a text-to-speech service to choose | the message, spoken |
| Voice satellites, through `assist_satellite.announce` | the message, announced |

A notification the Companion app spoke (`message: TTS`) goes out as its text; a command to the Companion app (`clear_notification`, `request_location_update` and the like) is not sent again. All targets are sent to at once; when some fail, the dialog keeps only those, with their errors, to try again. Every send is recorded like *Send again*, except to a target the journal does not record (*Do not record* in the [configuration](configuration.md)).

Sending a notification again to a phone and a kitchen speaker, with what each target receives:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/send-nordic-dark.png">
  <img src="screenshots/send-nordic-light.png" alt="Send to dialog" width="720">
</picture>
