export type Status = "sent" | "delivered" | "failed" | "mixed" | "unconfirmed" | "dismissed" | "replaced" | "withdrawn";
/** What the list can be limited to by status: failed in whole or in part, unconfirmed, or answered. */
export type StatusFilter = "failed" | "unconfirmed" | "answered";
export type RecipientKind = "person" | "entity" | "channel" | "everyone" | "speaker" | "chat";
export type OriginKind = "automation" | "script" | "user" | "integration" | "system" | "unknown";

export interface Recipient {
  kind: RecipientKind;
  id: string;
  name: string;
  picture: string | null;
  user_id: string | null;
}

export interface Origin {
  kind: OriginKind;
  entity_id: string | null;
  name: string | null;
  trace_key: string | null;
  run_id: string | null;
  user_id: string | null;
  integration?: string | null;
  /** Rebuilt from the recorder on first setup. */
  imported?: boolean;
}

export interface Answer {
  action: string;
  time: string;
  user_id: string | null;
  reply_text: string | null;
}

/** The state of one device: failed, else answered by whoever tapped a button there, else what a tag did there, else
 * unconfirmed or sent. */
export type DeviceState = "answered" | "sent" | "unconfirmed" | "replaced" | "withdrawn" | "failed";

export interface Call {
  channel: string;
  recipients: Recipient[];
  context_id: string;
  error?: string | null;
  group?: boolean;
  /** The error is a push the push server did not confirm in time, which may have arrived. */
  unconfirmed?: boolean;
  /** Replaced or withdrawn on its phone by a newer call with the same tag, when and by whom. */
  ended?: "replaced" | "withdrawn" | null;
  ended_time?: string | null;
  ended_by?: Origin | null;
  /** How the call ended on its device. */
  state: DeviceState;
  /** The group that made it; missing when not known, as for a record from an earlier version. */
  parent?: string | null;
}

export interface NotificationRecord {
  resent_from?: string | null;
  /** The earlier notifications it replaced or withdrew on a phone with its tag. */
  replaces?: string[];
  id: string;
  time: string;
  source: string;
  channel: string;
  title: string | null;
  message: string;
  data: Record<string, unknown> | null;
  recipients: Recipient[];
  origin: Origin;
  context_id: string;
  status: Status;
  error: string | null;
  /** The error is a push the push server did not confirm in time, which may have arrived. */
  unconfirmed?: boolean;
  /** What it counts as in the filters and counts: failed, or unconfirmed where nothing failed. */
  counts_as?: "failed" | "unconfirmed" | null;
  group: string | null;
  inner_calls: Call[];
  /** The state of each device the calls reached, by channel: one reached by several calls has the best of theirs. */
  device_states: Record<string, DeviceState>;
  /** The status the card shows: answered once a button was tapped, mixed while a device failed or is unconfirmed. */
  shown: Status | "answered";
  /** The notifications it replaced or withdrew and those that did so to it, as far as the user sees them; the events
   * send none. */
  links?: Links;
  trace_path: string | null;
  source_ref: string | null;
  status_time: string | null;
  status_by: Origin | null;
  answers: Answer[];
  /** Whether it has texts the server masked, as secrets; `get` with `reveal` sends them. */
  hidden?: boolean;
}

/** A notification another one links to. */
export interface Link {
  id: string;
  title: string | null;
  message: string;
  time: string;
}

/** The notifications one replaced or withdrew with its tag, and those that replaced or withdrew it, newest first. */
export interface Links {
  replaces: Link[];
  replaced_by: Link[];
}

export interface Page {
  records: NotificationRecord[];
  total?: number;
  groups?: Record<string, number>;
  days?: Day[];
}

/** A day of the timeline with its notifications, from local midnight to local midnight. */
export interface Day {
  day: string;
  since: string;
  until: string;
  count: number;
}

export type View = "time" | "origin";

export interface FacetOption {
  /** The key of an origin: an automation or script, `integration.<domain>`, or a kind without a name. */
  id: string;
  name: string | null;
}

export interface Facets {
  origins: FacetOption[];
}

export type RecordEvent =
  | { change: "added" | "updated"; record: NotificationRecord }
  | { change: "removed"; record_id: string }
  | { change: "reload"; record_id: string }
  | { change: "archived"; record_ids: string[] }
  | { change: "restored"; record_ids: string[] };

export interface Filters {
  text: string;
  status: StatusFilter | "";
  origin: string;
  /** The Companion app's tag, chosen by clicking it on a card. */
  tag: string;
  /** A time back from now, or a fixed span opened from the statistics. */
  period: Period | TimeRange;
  newestFirst: boolean;
}

export type Period = "" | "day" | "week" | "month" | "quarter";

export interface TimeRange {
  since: string;
  until: string;
  label: string;
}

export type StatisticsPeriod = "day" | "week" | "month" | "year";

export interface OriginStatistics {
  key: string;
  name: string | null;
  notifications: number;
  previous: number;
  with_buttons: number;
  answered: number;
  failed: number;
  previous_failed: number;
  bursts: number;
  night: number;
}

export interface Statistics {
  period: StatisticsPeriod;
  start: string;
  end: string;
  has_older: boolean;
  /** Whether the counts reach back to the start of the period compared with. */
  comparable: boolean;
  kept_since: string | null;
  /** The sums over the origins, `previous` for the part of the period before compared with. */
  totals: Omit<OriginStatistics, "key" | "name">;
  buckets: { start: string; counts: Record<string, number> }[];
  /** Notifications per weekday (Monday first) and hour. */
  heatmap: number[][];
  origins: OriginStatistics[];
}

export interface StatisticsSelection {
  range: TimeRange;
  origin?: { key: string; name: string };
  /** When the oldest single notification still kept was sent; null when none are. */
  keptSince: string | null;
}

export interface HassEntityState {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown>;
}

export interface HassConnection {
  sendMessagePromise<T>(message: Record<string, unknown>): Promise<T>;
  subscribeMessage<T>(
    callback: (message: T) => void,
    message: Record<string, unknown>,
    options?: { resubscribe?: boolean },
  ): Promise<() => Promise<void>>;
  addEventListener(event: "ready", listener: () => void): void;
  removeEventListener(event: "ready", listener: () => void): void;
}

export interface PanelInfo {
  title: string | null;
  url_path: string;
}

export interface HomeAssistant {
  connection: HassConnection;
  user?: { id: string; name: string; is_admin: boolean };
  language: string;
  locale?: { language: string; number_format?: string; time_zone?: "local" | "server"; first_weekday?: string };
  config: { time_zone: string };
  states: Record<string, HassEntityState>;
  dockedSidebar?: "docked" | "always_hidden" | "auto";
}
