import { afterEach, expect, test } from "vitest";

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

const settle = () => new Promise((resolve) => setTimeout(resolve, 100));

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
  await settle();
  const root = panel.shadowRoot!;
  const before = lists.length;

  root.querySelectorAll<HTMLButtonElement>("button.section.day")[1]!.click();
  await settle();
  await settle();

  expect(lists.length - before).toBe(1);
  expect(root.querySelector(".waiting")).toBeNull();
  const counts = [...root.querySelectorAll("button.section.day .group-count")].map((count) => count.textContent);
  expect(counts).toEqual(held ? ["1", String(held)] : ["1"]);
  const shown = [...root.querySelectorAll<HTMLElement>("notification-journal-record")].map((card) => card.dataset.id);
  expect(shown).toEqual(["today", ...yesterday.slice(0, held).map((known) => known.id)]);
});
