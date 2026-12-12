import { afterEach, expect, test } from "vitest";

import { localizer } from "../src/localize";
import type { NotificationJournalSend, Targets } from "../src/send";
import "../src/send";
import type { NotificationRecord } from "../src/types";

const ALEX = "notify_action mobile_app_alex";
const SAM = "notify_action mobile_app_sam";
const FAMILY = "notify_action family";
const UPSTAIRS = "notify_action upstairs";
const EVERYONE = "notify_action everyone";
const DISPLAY = "notify_entity notify.kitchen_display";

/** Family sends to the phones of Alex and Sam, Upstairs to Sam's phone and the tablet, Everyone to Family and the display. */
const TARGETS: Targets = {
  notify_entity: [{ entity_id: "notify.kitchen_display", name: "Kitchen display" }],
  notify_action: [
    { service: "mobile_app_alex", name: "Alex's phone", companion: true, broadcast: false },
    { service: "mobile_app_sam", name: "Sam's phone", companion: true, broadcast: false },
    { service: "mobile_app_tablet", name: "Hallway tablet", companion: true, broadcast: false },
    { service: "everyone", name: "Everyone", companion: false, broadcast: false },
    { service: "family", name: "Family", companion: false, broadcast: false },
    { service: "upstairs", name: "Upstairs", companion: false, broadcast: false },
  ],
  engines: [],
  speak: [],
  announce: [],
  same_medium: true,
  original: [FAMILY],
  members: {
    [FAMILY]: [ALEX, SAM],
    [UPSTAIRS]: [SAM, "notify_action mobile_app_tablet"],
    [EVERYONE]: [FAMILY, DISPLAY],
  },
};

interface Message {
  type: string;
  targets?: unknown[];
}

/** The dialog with the targets changed as given; `send` answers what it sends. */
async function dialog(
  changes: Partial<Targets> = {},
  send: (message: Message) => unknown = () => ({ errors: [] }),
): Promise<NotificationJournalSend> {
  const element = document.createElement("notification-journal-send") as NotificationJournalSend;
  Object.assign(element, {
    record: { id: "washer", title: "Washing machine", message: "The laundry is done." } as NotificationRecord,
    localize: localizer("en"),
    connection: {
      sendMessagePromise: async (message: Message) =>
        message.type.endsWith("/send") ? send(message) : { ...structuredClone(TARGETS), ...changes },
    },
  });
  document.body.append(element);
  await new Promise((resolve) => setTimeout(resolve));
  await element.updateComplete;
  return element;
}

/** The name of a row, without what it receives. */
function nameOf(row: Element): string {
  const name = row.querySelector(".name")!;
  return [...name.childNodes]
    .filter((node) => node.nodeType === Node.TEXT_NODE)
    .map((node) => node.textContent)
    .join("")
    .trim();
}

/** Each row by its name, those under a group after the group, indented by how deep they stand. */
function rows(element: NotificationJournalSend): string[] {
  return [...element.shadowRoot!.querySelectorAll<HTMLLabelElement>("label.option")].map((row) => {
    const box = row.querySelector("input")!;
    const state = box.disabled ? "reached" : box.checked ? "chosen" : "free";
    const depth = ancestors(row);
    return `${"  ".repeat(depth)}${nameOf(row)} ${state}`;
  });
}

function ancestors(row: Element): number {
  let depth = 0;
  for (let parent = row.parentElement; parent; parent = parent.parentElement) {
    if (parent.classList.contains("members")) depth++;
  }
  return depth;
}

/** Clicks the first row of that name, or the one `nth` rows of that name further down. */
async function click(element: NotificationJournalSend, name: string, nth = 0): Promise<void> {
  const row = [...element.shadowRoot!.querySelectorAll<HTMLLabelElement>("label.option")].filter(
    (each) => nameOf(each) === name,
  )[nth];
  row.querySelector("input")!.click();
  await element.updateComplete;
}

function footer(element: NotificationJournalSend): string {
  return element.shadowRoot!.querySelector("footer .hint")!.textContent!.trim();
}

afterEach(() => document.body.replaceChildren());

/** The rows of that name. */
function named(element: NotificationJournalSend, name: string): string[] {
  return rows(element).filter((row) => row.trim().startsWith(`${name} `));
}

async function search(element: NotificationJournalSend, text: string): Promise<void> {
  const input = element.shadowRoot!.querySelector<HTMLInputElement>("input[type=search]")!;
  input.value = text;
  input.dispatchEvent(new Event("input"));
  await element.updateComplete;
}

test("every target stands in its own section, and again under each group that sends to it", async () => {
  expect(rows(await dialog())).toEqual([
    "Alex's phone free",
    "Sam's phone free",
    "Hallway tablet free",
    "Kitchen display free",
    "Everyone free",
    "  Family free",
    "    Alex's phone free",
    "    Sam's phone free",
    "  Kitchen display free",
    "Family free",
    "  Alex's phone free",
    "  Sam's phone free",
    "Upstairs free",
    "  Sam's phone free",
    "  Hallway tablet free",
  ]);
});

test("a group chosen takes the place of a target it sends to that was chosen on its own", async () => {
  const element = await dialog();
  await click(element, "Sam's phone");
  expect(footer(element)).toBe("1 recipient chosen");

  await click(element, "Family");

  expect(named(element, "Family")).toEqual(["  Family chosen", "Family chosen"]);
  expect(named(element, "Sam's phone")).toEqual([
    "Sam's phone reached",
    "    Sam's phone reached",
    "  Sam's phone reached",
    "  Sam's phone reached",
  ]);
  expect(footer(element)).toBe("1 recipient chosen");
});

test("a group chosen reaches the groups within it and their targets", async () => {
  const element = await dialog();

  await click(element, "Everyone");

  expect(rows(element).slice(3, 10)).toEqual([
    "Kitchen display reached",
    "Everyone chosen",
    "  Family reached",
    "    Alex's phone reached",
    "    Sam's phone reached",
    "  Kitchen display reached",
    "Family reached",
  ]);
  expect(named(element, "Hallway tablet")).toEqual(["Hallway tablet free", "  Hallway tablet free"]);
});

test("a target in two chosen groups stays reached until neither is chosen", async () => {
  const element = await dialog();
  await click(element, "Family");
  await click(element, "Upstairs");
  expect(footer(element)).toBe("2 recipients chosen");

  await click(element, "Family");

  expect(footer(element)).toBe("1 recipient chosen");
  expect(named(element, "Sam's phone").every((row) => row.endsWith(" reached"))).toBe(true);
  expect(named(element, "Alex's phone").every((row) => row.endsWith(" free"))).toBe(true);
});

test("the search shows the groups above a target it finds, and every target of a group it finds", async () => {
  const element = await dialog();

  await search(element, "tablet");
  expect(rows(element)).toEqual(["Hallway tablet free", "Upstairs free", "  Hallway tablet free"]);

  await search(element, "upstairs");
  expect(rows(element)).toEqual(["Upstairs free", "  Sam's phone free", "  Hallway tablet free"]);
});

test("a target chosen stays in view, under its groups too, whatever the search", async () => {
  const element = await dialog();
  await click(element, "Alex's phone");

  await search(element, "tablet");

  expect(rows(element)).toEqual([
    "Alex's phone chosen",
    "Hallway tablet free",
    "Everyone free",
    "  Family free",
    "    Alex's phone chosen",
    "Family free",
    "  Alex's phone chosen",
    "Upstairs free",
    "  Hallway tablet free",
  ]);
});

test("a phone chosen under a group receives what the Companion app gets", async () => {
  const element = await dialog();
  await click(element, "Alex's phone", 1);
  await click(element, "Kitchen display");

  element.shadowRoot!.querySelector<HTMLButtonElement>("footer .primary-button")!.click();
  await element.updateComplete;

  const chosen = [...element.shadowRoot!.querySelectorAll(".chosen li")].map((row) => row.textContent!.trim());
  expect(chosen).toEqual([
    expect.stringMatching(/^Alex's phone\s+Receives title, message, image, buttons and tag\.$/),
    expect.stringMatching(/^Kitchen display\s+Receives title and message\.$/),
  ]);
});

test("a target that receives other than its section says what it receives", async () => {
  const element = await dialog();

  const hints = [...element.shadowRoot!.querySelectorAll("label.option")].flatMap((row) => {
    const hint = row.querySelector(".receives-hint");
    return hint ? [`${nameOf(row)}: ${hint.textContent}`] : [];
  });

  const phone = "Receives title, message, image, buttons and tag.";
  expect(hints).toEqual(
    ["Alex's phone", "Sam's phone", "Alex's phone", "Sam's phone", "Sam's phone", "Hallway tablet"].map(
      (name) => `${name}: ${phone}`,
    ),
  );
});

test("Original marks a group wherever it stands", async () => {
  const element = await dialog();

  const original = [...element.shadowRoot!.querySelectorAll("label.option:has(.original)")];

  expect(original.map(nameOf)).toEqual(["Family", "Family"]);
});

test("groups that send to each other can be chosen", async () => {
  const element = await dialog({
    notify_entity: [
      { entity_id: "notify.upstairs", name: "Upstairs" },
      { entity_id: "notify.downstairs", name: "Downstairs" },
    ],
    notify_action: [],
    original: [],
    members: {
      "notify_entity notify.upstairs": ["notify_entity notify.downstairs"],
      "notify_entity notify.downstairs": ["notify_entity notify.upstairs"],
    },
  });

  await click(element, "Upstairs");

  expect(rows(element)).toEqual([
    "Upstairs chosen",
    "  Downstairs reached",
    "    Upstairs chosen",
    "Downstairs reached",
    "  Upstairs chosen",
    "    Downstairs reached",
  ]);
  expect(footer(element)).toBe("1 recipient chosen");
});

test("a group that failed is offered again on its own, the targets it sends to still reached", async () => {
  const sent: unknown[][] = [];
  const element = await dialog({}, (message) => {
    sent.push(message.targets!);
    return { errors: ["Unreachable"] };
  });
  await click(element, "Family");
  element.shadowRoot!.querySelector<HTMLButtonElement>("footer .primary-button")!.click();
  await element.updateComplete;

  element.shadowRoot!.querySelector<HTMLButtonElement>("footer .primary-button")!.click();
  await new Promise((resolve) => setTimeout(resolve));
  await element.updateComplete;
  element.shadowRoot!.querySelector<HTMLButtonElement>("footer .text-button")!.click();
  await element.updateComplete;

  expect(sent).toEqual([[{ kind: "notify_action", service: "family" }]]);
  expect(named(element, "Family")).toEqual(["  Family chosen", "Family chosen"]);
  expect(named(element, "Alex's phone").every((row) => row.endsWith(" reached"))).toBe(true);
});

test("the Companion app's own action is not shown", async () => {
  const element = await dialog({
    notify_action: [
      { service: "mobile_app_alex", name: "Alex's phone", companion: true, broadcast: false },
      { service: "notify", name: "Notify", companion: false, broadcast: true },
    ],
    original: [],
    members: {},
  });

  expect(rows(element)).toEqual(["Alex's phone free", "Kitchen display free"]);
});
