# Failures and status

How a call fails or stays unconfirmed, and how a notification's status follows from its devices. The target behaviour is in [Failures](../how-it-records.md#failures).

## Where failures come from

| Source | Read by | Why |
|--------|---------|-----|
| Log lines of `mobile_app.notify` | `failures.py` | The Companion app catches a failed push and only logs it |
| Log lines of `group.notify` (`GROUP_FAILURE`) | `failures.py` | A legacy group logs a member it could not reach |
| Errors raised when sending again | `websocket_api` | *Send again* and *Send to …* call the actions themselves |
| Errors in a trace step | `traces.py` | An automation or script keeps the error in its trace |
| Errors logged by an automation without `id` | `traces._RunFailedLog` | It stores no trace |

The log handlers run inside the call that logs (`logs.LogReader`) and never raise into it.

## Log lines

`current_call` (a context variable) holds the record and channel of the call that runs, so a log line finds its call. Where the call's event came late, `recent_calls` stands in (`PUSH_WINDOW`, `GROUP_LOG_WINDOW`).

A group's log line fails the member at the group's record. A member that made no call, because Home Assistant rejected it, gets one of its own (`store.fail_member`).

## Unconfirmed

A line starting with `PUSH_TIMEOUT` means the push server did not answer in 10 seconds, though it may have sent the push. The call is marked `unconfirmed`, also when the timeout is raised by a call that reached a Companion app phone (`recipients.push_unconfirmed`). `tests/test_mobile_app_internals.py` checks the Companion app's text, and `internals.py` does so on a user's installation.

## Raised errors

Home Assistant raises only the first error of a call to several notify entities, so `mark_failed` with `each` gives it to every device. A device that already failed for sure keeps the error, and nothing else is marked. A timeout raised first may therefore hide another device's failure. A legacy action's error stays the record's.

`mark_failed` reports `failed` or `unconfirmed`, which fire their events, only when a device is newly in that state (`store._newly`); otherwise `updated`. `_publish` drops an `unconfirmed` that an answer or a tag settled meanwhile (`NotificationRecord.awaits_confirmation`). A notification reopened as unconfirmed is only `updated`: a newer one reports its own failure, and a cleared one was no longer wanted.

## Traces

`traces.py` notes the run when the notification is added (`on_add`, before the action runs), reads the trace whenever the automation or script writes its state, and fails the notification whose action and text match a failed step.

An automation without `id` keeps its trace only while it runs. `_RunFailedLog` reads it when the run logs its error, and fails the notifications of the run's context (`RunWatcher._untraced`). An error a step continues on is logged before it reaches the trace, so without a stored trace it is seen only when a later error ends the run.

## Status

| Level | Rule | Code |
|-------|------|------|
| Call | *failed* first, then what a tag did, else *sent* or *unconfirmed* | `Call.state` |
| Device | The best state of the calls that reached it | `models.device_states`, `DEVICE_RANK` |
| Group | The state its devices share, *mixed* when they differ | `models.device_states` |
| Shown | *answered* for calls to a user who answered, unless a device failed or is unconfirmed | `NotificationRecord.shown` |
| Counts as | *failed* or *unconfirmed* when the notification or a device of its mixed group is | `models.counts_as`, column `counts_as` |

- A button tapped changes no stored status; `shown` is worked out on reading, for a user limited to their own notifications from their answers only.
- `counts_as` is stored, so the status filters, the failed counts and the panel agree.
- A failure replaces *unconfirmed*, never the other way round, and a status without a failure replaces only *sent*, *unconfirmed* or *mixed* (`store._next_status`).

---

[← Recording](recording.md) · [Development](../../DEVELOPMENT.md) · [Tags →](tags.md)
