import type { NotificationRecord } from "../src/types";

/** A made-up notification; the tests change what they look at. */
export function record(changes: Partial<NotificationRecord> = {}): NotificationRecord {
  return {
    id: "01JNOTIFICATION",
    time: "2026-11-21T15:40:00+00:00",
    source: "notify",
    channel: "notify.mobile_app_phone_a",
    title: "Laundry",
    message: "The washer is done",
    data: null,
    recipients: [{ kind: "person", id: "person.alex", name: "Alex", picture: null, user_id: "user-alex" }],
    origin: {
      kind: "automation",
      entity_id: "automation.washer_done",
      name: "Washer done",
      trace_key: "automation.washer_done",
      run_id: "run-1",
      user_id: null,
    },
    context_id: "context-1",
    status: "sent",
    error: null,
    group: null,
    inner_calls: [],
    device_states: {},
    shown: "sent",
    trace_path: null,
    source_ref: null,
    status_time: null,
    status_by: null,
    answers: [],
    ...changes,
  };
}

/** A notification with the Companion app's own data (`data.data`). */
export function withApp(data: Record<string, unknown>, changes: Partial<NotificationRecord> = {}): NotificationRecord {
  return record({ ...changes, data: { data } });
}
