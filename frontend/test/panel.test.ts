import { afterEach, expect, test, vi } from "vitest";

import "../src/panel";
import type { Day, NotificationRecord, RecordEvent } from "../src/types";
import { record } from "./records";

const DAY = 86_400_000;
const TODAY = Date.UTC(2026, 10, 21);

interface Message {
  type: string;
  since?: string;
  until?: string;
  offset?: number;
  limit?: number;
  days?: boolean;
}

/** A made-up Home Assistant whose journal holds `records` and counts its days as `days` says; `send` sends an event. */
function home(records: NotificationRecord[], days: Day[]) {
  const lists: Message[] = [];
  let received: (event: RecordEvent) => void = () => undefined;
  const connection = {
    sendMessagePromise: async (message: Message) => {
      await new Promise((resolve) => setTimeout(resolve, 1));
      if (message.type !== "notification_journal/list") return { origins: [] };
      lists.push(message);
      const matching = records.filter(
        (known) => (!message.since || known.time >= message.since) && (!message.until || known.time < message.until),
      );
      const offset = message.offset ?? 0;
      return {
        records: matching.slice(offset, offset + (message.limit ?? 50)),
        total: matching.length,
        ...(message.days ? { days: days.map((known) => ({ ...known })) } : {}),
      };
    },
    subscribeMessage: async (callback: (event: RecordEvent) => void) => {
      received = callback;
      return async () => {};
    },
    addEventListener() {},
    removeEventListener() {},
  };
  const hass = {
    connection,
    user: { id: "user-alex", name: "Alex", is_admin: true },
    language: "en",
    locale: { language: "en", time_zone: "server" },
    config: { time_zone: "UTC" },
    states: {},
  };
  return { hass, lists, send: (event: RecordEvent) => received(event) };
}

function day(start: number, count: number): Day {
  return {
    day: new Date(start).toISOString().slice(0, 10),
    since: new Date(start).toISOString(),
    until: new Date(start + DAY).toISOString(),
    count,
  };
}

afterEach(() => document.body.replaceChildren());

// A count can be off, as when what a day holds changed between reading its count and loading it.
test.each([
  { counted: 3, held: 2 },
  { counted: 1, held: 2 },
  { counted: 2, held: 0 },
])("a day counted $counted that holds $held notifications shows those it holds", async ({ counted, held }) => {
  const at = (time: number) => new Date(time).toISOString();
  const today = [record({ id: "today", time: at(TODAY + 3_600_000) })];
  const yesterday = [
    record({ id: "y2", time: at(TODAY - DAY + 2000) }),
    record({ id: "y1", time: at(TODAY - DAY + 1000) }),
  ];
  const { hass, lists } = home([...today, ...yesterday.slice(0, held)], [day(TODAY, 1), day(TODAY - DAY, counted)]);
  const panel = document.createElement("notification-journal-panel") as HTMLElement & { hass: unknown };
  panel.hass = hass;
  document.body.append(panel);
  const root = panel.shadowRoot!;
  const headers = () => root.querySelectorAll<HTMLButtonElement>("button.section.day");
  const counts = () => [...headers()].map((header) => header.querySelector(".group-count")?.textContent);
  const shown = () =>
    [...root.querySelectorAll<HTMLElement>("notification-journal-record")].map((card) => card.dataset.id);
  await vi.waitFor(() => expect(shown()).toEqual(["today"]));
  const before = lists.length;

  headers()[1]!.click();

  await vi.waitFor(() => expect(counts()).toEqual(held ? ["1", String(held)] : ["1"]));
  expect(shown()).toEqual(["today", ...yesterday.slice(0, held).map((known) => known.id)]);
  expect(root.querySelector(".waiting")).toBeNull();
  // Long enough for a day that keeps reloading to ask again, as it did every few milliseconds.
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(lists.length - before).toBe(1);
});

/** The panel on the timeline of `records`, all of today, with what it shows and the cards it lists. */
async function timeline(records: NotificationRecord[], days: Day[]) {
  const made = home(records, days);
  const panel = document.createElement("notification-journal-panel") as HTMLElement & { hass: unknown };
  panel.hass = made.hass;
  document.body.append(panel);
  const root = panel.shadowRoot!;
  const shown = () =>
    [...root.querySelectorAll<HTMLElement>("notification-journal-record")].map((card) => card.dataset.id);
  const counts = () =>
    [...root.querySelectorAll("button.section.day")].map((header) => header.querySelector(".group-count")?.textContent);
  const count = () => counts()[0];
  return { ...made, shown, count, counts };
}

test("notifications archived in another window leave the list with their day's count", async () => {
  const at = (offset: number) => new Date(TODAY + offset).toISOString();
  const today = [record({ id: "b", time: at(2000) }), record({ id: "a", time: at(1000) })];
  const { send, shown, count } = await timeline(today, [day(TODAY, 2)]);
  await vi.waitFor(() => expect(shown()).toEqual(["b", "a"]));

  send({ change: "archived", record_ids: ["b"] });

  await vi.waitFor(() => expect(shown()).toEqual(["a"]));
  expect(count()).toBe("1");
});

test("a notification archived in another window from a day not loaded leaves that day's count", async () => {
  const at = (offset: number) => new Date(TODAY + offset).toISOString();
  // A first page full of today, so yesterday's notification is not loaded.
  const today = Array.from({ length: 50 }, (_, index) => record({ id: `t${index}`, time: at(60_000 - index * 1000) }));
  const yesterday = record({ id: "y", time: at(1000 - DAY) });
  const records = [...today, yesterday];
  const days = [day(TODAY, 50), day(TODAY - DAY, 1)];
  const { send, shown, counts } = await timeline(records, days);
  await vi.waitFor(() => expect(shown()).toHaveLength(50));
  expect(counts()).toEqual(["50", "1"]);

  records.splice(0, 1);
  records.pop();
  days.splice(0, 2, day(TODAY, 49));
  send({ change: "archived", record_ids: ["t0", "y"] });

  await vi.waitFor(() => expect(counts()).toEqual(["49"]));
  expect(shown()).not.toContain("t0");
});

test("notifications restored in another window load into the list", async () => {
  const at = (offset: number) => new Date(TODAY + offset).toISOString();
  const restored = record({ id: "b", time: at(2000) });
  const records = [record({ id: "a", time: at(1000) })];
  const days = [day(TODAY, 1)];
  const { send, shown, count } = await timeline(records, days);
  await vi.waitFor(() => expect(shown()).toEqual(["a"]));

  records.unshift(restored);
  days[0] = day(TODAY, 2);
  send({ change: "restored", record_ids: ["b"] });

  await vi.waitFor(() => expect(shown()).toEqual(["b", "a"]));
  expect(count()).toBe("2");
});

test("hidden texts show on a click and hide again on the next one or when the notification changes", async () => {
  const masked = record({ id: "code", time: new Date(TODAY).toISOString(), message: "Code ••••", hidden: true });
  const { hass, send } = home([masked, record({ id: "plain", time: masked.time })], [day(TODAY, 2)]);
  const list = hass.connection.sendMessagePromise;
  const asked: object[] = [];
  hass.connection.sendMessagePromise = async (message) => {
    if (message.type !== "notification_journal/get") return list(message);
    asked.push(message);
    return { ...masked, message: "Code \uE0004711\uE001", hidden: true } as never;
  };
  const panel = document.createElement("notification-journal-panel") as HTMLElement & { hass: unknown };
  panel.hass = hass;
  document.body.append(panel);
  const card = (id: string) => panel.shadowRoot!.querySelector(`notification-journal-record[data-id="${id}"]`);
  const toggle = () => card("code")!.shadowRoot!.querySelector<HTMLButtonElement>(".veil")!;
  const message = () => card("code")!.shadowRoot!.querySelector(".message")!.textContent!.trim();
  await vi.waitFor(() => expect(toggle().title).toBe("Show hidden text"));
  expect(card("plain")!.shadowRoot!.querySelector(".veil")).toBeNull();
  expect(message()).toBe("Code ••••");

  toggle().click();
  await vi.waitFor(() => expect(message()).toBe("Code 4711"));
  expect(asked).toEqual([{ type: "notification_journal/get", record_id: "code", archived: false, reveal: true }]);
  expect(toggle().title).toBe("Hide text");

  toggle().click();
  await vi.waitFor(() => expect(message()).toBe("Code ••••"));

  toggle().click();
  await vi.waitFor(() => expect(message()).toBe("Code 4711"));
  send({ change: "updated", record: { ...masked, shown: "answered" } });
  await vi.waitFor(() => expect(message()).toBe("Code ••••"));
});
