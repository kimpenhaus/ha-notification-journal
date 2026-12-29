import { html, render } from "lit";
import { expect, test } from "vitest";

import { localizer } from "../src/localize";
import { markdown } from "../src/markdown";
import type { NotificationJournalRecord } from "../src/record";
import "../src/record";
import { unmarked } from "../src/veil";
import type { NotificationRecord } from "../src/types";
import { record, withApp } from "./records";

const shown = (text: string): string => `\uE000${text}\uE001`;

function drawn(text: string): HTMLElement {
  const host = document.createElement("div");
  render(
    markdown(text, { failed: new Set(), fail: () => {} }, (hidden) => html`<button>${hidden}</button>`),
    host,
  );
  return host;
}
const fields = (host: ParentNode): (string | null)[] =>
  [...host.querySelectorAll("button")].map((button) => button.textContent);

test("a hidden text in Markdown is drawn as it is, never read as Markdown", () => {
  const host = drawn(`**${shown("a*b*c &amp; <b>")}** and \`${shown("x")}\`\n\n- ${shown("[y](/z)")}`);

  expect(fields(host)).toEqual(["a*b*c &amp; <b>", "x", "[y](/z)"]);
  expect(host.querySelector("strong > button, code > button")).not.toBeNull();
  expect(host.querySelector("em, a, b")).toBeNull();
  expect(fields(drawn("**••••** and [a door](/doors/••••)"))).toEqual(["••••", "••••"]);
});

test("an address with a hidden text is opened and loaded only once it is shown", () => {
  const text = (code: string): string =>
    `[Door](/doors/${code}) ![Gate](https://cam.example/a.jpg?key=${code}) http://cam.example/${code}`;

  const hidden = drawn(text("••••"));
  expect(hidden.querySelector("a, img")).toBeNull();
  expect(hidden.textContent).toBe("Door •••• Gate •••• http://cam.example/••••");
  expect(fields(hidden)).toEqual(["••••", "••••", "••••"]);

  const open = drawn(text(shown("4711")));
  expect([...open.querySelectorAll("a")].map((link) => link.getAttribute("href"))).toEqual([
    "/doors/4711",
    "http://cam.example/4711",
  ]);
  expect(open.querySelector("img")!.getAttribute("src")).toBe("https://cam.example/a.jpg?key=4711");
  expect(fields(open)).toEqual(["4711", "4711", "4711"]);

  // Without a text the address stands in, and once it loads the picture keeps the field to hide it again.
  expect(drawn("![](https://cam.example/••••)").textContent).toBe("https://cam.example/••••");
  expect(fields(drawn(`![](https://cam.example/${shown("4711")})`))).toEqual(["4711"]);
});

test.each(["&#xE000;0&#xE001;", "&#57344;0&#57345;"])("a text cannot refer to a hidden one: %s", (written) => {
  const host = drawn(
    `${shown("4711")} ![x](https://a.example/?q=${written}) [y](https://a.example/?q=${written}) ${written}`,
  );

  expect(fields(host)).toEqual(["4711"]);
  expect(host.querySelector("img")!.getAttribute("src")).toBe("https://a.example/?q=\uE0000\uE001");
  expect(host.querySelector("a")!.getAttribute("href")).toBe("https://a.example/?q=\uE0000\uE001");
});

test("a definition with a hidden text is shown as text only where it may be one", () => {
  const texts = (...parts: string[]): string[] =>
    parts.map((text) => drawn(text).textContent!.replace(/\s+/g, " ").trim());
  const door = (address: string): string => `[Door][d]\n\n[d]: ${address}`;

  expect(texts(door("https://x.example/••••"), door(`https://x.example/${shown("4711")}`))).toEqual([
    "Door ••••",
    "Door 4711",
  ]);
  expect(texts(door("••••"), door(shown("https://x.example/4711")))).toEqual([
    "Door[d]: ••••",
    "Door https://x.example/4711",
  ]);
  const error = (code: string): string => `[ERROR] happened\n\n[ERROR]: code-${code} "gate jammed"`;
  expect(texts(error("••••"), error(shown("4711")))).toEqual([
    'ERROR happened[ERROR]: code-•••• "gate jammed"',
    'ERROR happened[ERROR]: code-4711 "gate jammed"',
  ]);
});

async function card(marked: NotificationRecord, changes: object = {}): Promise<NotificationJournalRecord> {
  const element = document.createElement("notification-journal-record") as NotificationJournalRecord;
  const revealed = JSON.stringify(marked).includes("\uE000");
  Object.assign(element, {
    record: unmarked(marked),
    marked: revealed ? marked : undefined,
    localize: localizer("en"),
    clock: { language: "en", timeZone: "UTC" },
    ...changes,
  });
  document.body.append(element);
  await element.updateComplete;
  return element;
}

/** A notification with a code in each of its texts. */
const secret = (code: string): NotificationRecord =>
  withApp(
    {
      image: `https://cam.example/a.jpg?key=${code}`,
      note: code,
      actions: [{ action: "OPEN", title: `Open ${code}` }, { action: "NO" }],
    },
    {
      hidden: true,
      title: `Title ${code}`,
      message: `Code ${code}`,
      error: `Error ${code}`,
      answers: [
        { action: "OPEN", time: "2026-11-21T15:41:00+00:00", user_id: null, reply_text: `Thanks, ${code}` },
        { action: "NO", time: "2026-11-21T15:42:00+00:00", user_id: null, reply_text: null },
      ],
    },
  );

test.each([
  ["••••", "••••", 1],
  [shown("4711"), "4711", 0],
])("every hidden text of a card is a field to click: %s", async (code, text, withoutPicture) => {
  const clicked: string[] = [];
  const element = await card(secret(code), { toggleHidden: (id: string) => clicked.push(id) });
  const root = element.shadowRoot!;
  for (const toggle of [".details", ".data-toggle"]) {
    root.querySelector<HTMLButtonElement>(toggle)!.click();
    await element.updateComplete;
  }

  const veils = [...root.querySelectorAll<HTMLButtonElement>("button.veil")];
  const inside = (selector: string): string[] =>
    veils.filter((field) => field.closest(selector)).map((field) => field.textContent!.trim());
  expect(inside("h3")).toEqual([text]);
  expect(inside(".message")).toEqual([text]);
  expect(inside(".error")).toEqual([text]);
  expect(inside(".buttons")).toEqual([text]);
  expect(inside(".answers")).toEqual([text, text]);
  expect(inside(".json")).toEqual([text, text, text]);
  expect(inside(".media-hidden")).toHaveLength(withoutPicture);
  expect(root.querySelectorAll("img[src^='https://cam.example']")).toHaveLength(1 - withoutPicture);
  expect(root.querySelector("article")!.textContent).not.toMatch(/[\uE000\uE001]/);
  veils[0]!.click();
  expect(clicked).toEqual([element.record.id]);
});

test("a hidden text is no field to click while selecting, and none without hidden texts", async () => {
  const selecting = await card(secret("••••"), { selectable: true });
  expect(selecting.shadowRoot!.querySelector("h3 span.veil")!.textContent!.trim()).toBe("••••");
  expect(selecting.shadowRoot!.querySelector("button.veil")).toBeNull();

  const plain = await card(record({ message: "Wait ••••" }));
  expect(plain.shadowRoot!.querySelector(".veil")).toBeNull();
});
