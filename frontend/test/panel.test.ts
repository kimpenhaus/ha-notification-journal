import { afterEach, expect, test, vi } from "vitest";

import "../src/panel";
import type { Day, NotificationRecord } from "../src/types";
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

/** A made-up Home Assistant whose journal holds `records` and counts its days as `days` says. */
function home(records: NotificationRecord[], days: Day[]) {
  const lists: Message[] = [];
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
        ...(message.days ? { days } : {}),
      };
    },
    subscribeMessage: async () => async () => {},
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
  return { hass, lists };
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

// A count can be off when a notification was archived or restored in another window, which sends no event.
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
