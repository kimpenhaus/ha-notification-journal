# Origin

How the journal finds the automation, script, user or integration behind a call (`origin.py`, `runs.py`).

## Late events

Home Assistant keeps the running trace in a context variable. Since 2026.7 an event fired during another event's dispatch reaches its listeners only afterwards, in the wrong asyncio context; its `context` stays right. Typical: an automation started by a state change that calls an action before it waits for anything. So `runs.py` follows `automation_triggered` and `script_started`, which come in each run's context before its first call, also for automations without `id`.

## A call's run

`Runs` keeps the runs per context until the automation's or script's `current` attribute drops to 0. A call's run is the one the context variable names, else the latest of its context (`origin._run`). Without a followed run, `origin` looks among the traces Home Assistant keeps (`_untraced_run` for automations without `id`).

> [!IMPORTANT]
> These are internals of the trace integration. `tests/test_trace_internals.py` checks what `origin`, `runs` and `traces` read, so a Home Assistant update that changes them fails there. On a user's installation, a changed trace costs the origin, never the notification. `internals.py` checks the kept traces, apart from their steps, and the notify services `recipients` reads, and a repair issue names what changed.

## Integrations

Without run or user, `frame.get_integration_frame()` finds the integration on the call stack. A custom integration becomes the origin; a built-in one counts as Home Assistant. This integration and `persistent_notification` are skipped.

## Names

A notification keeps its origin's name from when it was sent; the WebSocket commands show the current one (`OriginNames`), looked up once per request.

---

[← Tags](tags.md) · [Development](../../DEVELOPMENT.md) · [Import from the recorder →](import.md)
