import { afterEach, expect, test } from "vitest";

import { localizer } from "../src/localize";
import type { NotificationJournalRecord } from "../src/record";
import "../src/record";
import type { Call, Link, NotificationRecord, Origin } from "../src/types";
import { record, withApp } from "./records";

const ENDED = "2026-11-21T15:45:00+00:00";
const GATE: Origin = {
  kind: "automation",
  entity_id: "automation.gate_bell",
  name: "Gate bell",
  trace_key: "automation.gate_bell",
  run_id: "run-2",
  user_id: null,
};

/** A notification with the tag `washer` that ended at 15:45, and the newer notifications linked to it. */
function ended(
  status: "replaced" | "withdrawn",
  replacedBy: Partial<Link>[] = [],
  changes: Partial<NotificationRecord> = {},
): NotificationRecord {
  return withApp(
    { tag: "washer" },
    {
      status,
      shown: status,
      status_time: ENDED,
      status_by: GATE,
      links: {
        replaces: [],
        replaced_by: replacedBy.map((link, index) => ({
          id: `newer-${index}`,
          title: "Driveway",
          message: "Someone is at the gate",
          time: ENDED,
          ...link,
        })),
      },
      ...changes,
    },
  );
}

async function card(shown: NotificationRecord, changes: object = {}): Promise<NotificationJournalRecord> {
  const element = document.createElement("notification-journal-record") as NotificationJournalRecord;
  Object.assign(element, {
    record: shown,
    localize: localizer("en"),
    clock: { language: "en", timeZone: "UTC" },
    ...changes,
  });
  document.body.append(element);
  await element.updateComplete;
  return element;
}

/** The section of the tag of a card with its details open. */
async function tagSection(shown: NotificationRecord): Promise<HTMLElement> {
  const element = await card(shown);
  element.shadowRoot!.querySelector<HTMLButtonElement>("button.more.details")!.click();
  await element.updateComplete;
  return element.shadowRoot!.querySelector("button.chip.tag")!.closest("section")!;
}

afterEach(() => document.body.replaceChildren());

test("a replaced notification without a link to what replaced it says when, on its own line below its tag", async () => {
  const section = await tagSection(ended("replaced"));

  const note = section.querySelector(".status-note");
  expect(note?.textContent).toBe("Replaced 03:45 PM by Gate bell");
  expect(note?.parentElement).toBe(section);
  expect(note?.previousElementSibling?.matches("button.chip.tag")).toBe(true);
});

test("a replaced notification names what replaced it once, in its link", async () => {
  const section = await tagSection(ended("replaced", [{}]));

  expect(section.querySelector(".status-note")).toBeNull();
  expect(section.querySelector(".links")?.textContent).toContain("Driveway");
});

test("a withdrawn notification names what withdrew it once, in its link", async () => {
  const section = await tagSection(ended("withdrawn", [{ title: null, message: "clear_notification" }]));

  expect(section.querySelector(".status-note")).toBeNull();
  expect(section.querySelector(".links [title^='Withdrawn by']")).not.toBeNull();
});

test("a notification replaced on its last phone by one no link leads to still says when", async () => {
  const phone = (channel: string, time: string): Call => ({
    channel,
    recipients: [],
    context_id: "context-1",
    ended: "replaced",
    ended_time: time,
    ended_by: GATE,
    state: "replaced",
    parent: "notify.family",
  });
  const earlier = "2026-11-21T15:42:00+00:00";
  const section = await tagSection(
    ended("replaced", [{ time: earlier }], {
      channel: "notify.family",
      group: "notify.family",
      inner_calls: [phone("notify.mobile_app_phone_a", earlier), phone("notify.mobile_app_phone_b", ENDED)],
      device_states: { "notify.mobile_app_phone_a": "replaced", "notify.mobile_app_phone_b": "replaced" },
    }),
  );

  expect(section.querySelector(".status-note")?.textContent).toBe("Replaced 03:45 PM by Gate bell");
  expect(section.querySelector(".links")?.textContent).toContain("Driveway");
});

const FOLDED = "<details><summary>Plan</summary>\n\n| Slot |\n|---|\n| 17:00 |\n\n</details>";

test("a notification under the bell shows its Markdown in full before the details are open", async () => {
  const message = (
    await card(record({ source: "persistent_notification", message: FOLDED }))
  ).shadowRoot!.querySelector(".message")!;

  expect(message.classList.contains("clamp")).toBe(false);
  expect(message.querySelector("details td")?.textContent).toBe("17:00");
});

test("any other notification shows its message as the text it was sent as", async () => {
  const message = (await card(record({ source: "notify", message: FOLDED }))).shadowRoot!.querySelector(".message")!;

  expect(message.classList.contains("clamp")).toBe(true);
  expect(message.querySelector("details")).toBeNull();
  expect(message.textContent).toBe(FOLDED);
});

test("unfolding a section while selecting does not select the card, a tap beside it does", async () => {
  const element = await card(record({ source: "persistent_notification", message: FOLDED }), { selectable: true });
  let selected = 0;
  element.addEventListener("notification-select", () => (selected += 1));

  element.shadowRoot!.querySelector<HTMLElement>("summary")!.click();
  expect(selected).toBe(0);
  element.shadowRoot!.querySelector<HTMLElement>(".message")!.click();
  expect(selected).toBe(1);
});

test("an image in the text that does not load becomes a link", async () => {
  const element = await card(record({ source: "persistent_notification", message: "![Front door](/local/door.jpg)" }));
  element.shadowRoot!.querySelector(".message img")!.dispatchEvent(new Event("error"));
  await element.updateComplete;

  expect(element.shadowRoot!.querySelector(".message img")).toBeNull();
  expect(element.shadowRoot!.querySelector(".message a")?.getAttribute("href")).toBe("/local/door.jpg");
});
