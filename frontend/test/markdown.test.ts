import { render } from "lit";
import { describe, expect, it } from "vitest";

import { markdown } from "../src/markdown";

function rendered(text: string, failed: string[] = [], fail: (address: string) => void = () => {}): HTMLElement {
  const host = document.createElement("div");
  render(markdown(text, { failed: new Set(failed), fail }), host);
  return host;
}

describe("markdown", () => {
  it("keeps plain text as it is, markup included", () => {
    const host = rendered("<font color=red>Door</font> & <ha-alert>window</ha-alert>");
    expect(host.textContent).toBe("<font color=red>Door</font> & <ha-alert>window</ha-alert>");
    expect(host.querySelector("font, ha-alert")).toBeNull();
  });

  it("renders code, bold and italic", () => {
    const host = rendered("Run `backup` **now**, *today*");
    expect(host.querySelector("code")?.textContent).toBe("backup");
    expect(host.querySelector("strong")?.textContent).toBe("now");
    expect(host.querySelector("em")?.textContent).toBe("today");
    expect(host.textContent).toBe("Run backup now, today");
  });

  it("renders code and links inside bold, but leaves code as it is", () => {
    const host = rendered("**Check [the door](/lovelace/doors)** and `**not this**`");
    expect(host.querySelector("strong a")?.getAttribute("href")).toBe("/lovelace/doors");
    expect(host.querySelector("code")?.textContent).toBe("**not this**");
  });

  it("opens a web address in a new tab without a referrer", () => {
    const link = rendered("See [the forecast](https://example.com/weather)").querySelector("a")!;
    expect(link.getAttribute("href")).toBe("https://example.com/weather");
    expect(link.target).toBe("_blank");
    expect(link.rel).toBe("noopener noreferrer");
  });

  it("opens a path on this Home Assistant in place", () => {
    const link = rendered("Open [the camera](/lovelace/cameras)").querySelector("a")!;
    expect(link.getAttribute("href")).toBe("/lovelace/cameras");
    expect(link.target).toBe("");
  });

  it("shows the label only for an address it does not open", () => {
    const host = rendered("[Click](javascript:void) and [there](//example.com)");
    expect(host.querySelector("a")).toBeNull();
    expect(host.textContent).toBe("Click and there");
  });

  it("links an address without Markdown around it", () => {
    expect(rendered("See https://example.com/a now").querySelector("a")?.getAttribute("href")).toBe(
      "https://example.com/a",
    );
  });

  it("shows an image from this Home Assistant or the web, unsigned and without a referrer", () => {
    const images = [
      ...rendered("![Front door](/local/door.jpg) ![](https://example.com/a.jpg)").querySelectorAll("img"),
    ];
    expect(images.map((image) => [image.getAttribute("src"), image.getAttribute("alt")])).toEqual([
      ["/local/door.jpg", "Front door"],
      ["https://example.com/a.jpg", ""],
    ]);
    expect(images[0].getAttribute("referrerpolicy")).toBe("no-referrer");
  });

  it("links an image that did not load, by its address without a text, but not inside a link", () => {
    const failed = ["/local/door.jpg", "https://example.com/a.jpg"];
    const host = rendered("![Front door](/local/door.jpg) ![](https://example.com/a.jpg)", failed);
    expect(host.querySelector("img")).toBeNull();
    expect([...host.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Front door", "/local/door.jpg"],
      ["https://example.com/a.jpg", "https://example.com/a.jpg"],
    ]);
    const linked = rendered("[![Front door](/local/door.jpg)](/lovelace/cameras)", failed);
    expect(linked.querySelectorAll("a")).toHaveLength(1);
    expect(linked.querySelector("a")?.textContent).toBe("Front door");
  });

  it("reports an image that does not load", () => {
    const reported: string[] = [];
    const host = rendered("![Front door](/local/door.jpg)", [], (address) => reported.push(address));
    host.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(reported).toEqual(["/local/door.jpg"]);
  });

  it.each([
    "javascript:alert(1)",
    "data:image/svg+xml,x",
    "//example.com/a.jpg",
    "door.jpg",
    "/media/local/door.jpg",
    "/api/camera_proxy/camera.door?token=1",
    "/local/../media/local/door.jpg",
    `${location.origin}/media/local/door.jpg`,
  ])("shows only the text of an image at %s, which it may not load or which needs a login", (address) => {
    const host = rendered(`![Door](${address})`);
    expect(host.querySelector("img, a")).toBeNull();
    expect(host.textContent).toBe("Door");
  });

  it("opens the image that did not load itself, not a page of the frontend", () => {
    const link = rendered("![Front door](/local/door.jpg)", ["/local/door.jpg"]).querySelector("a")!;
    let handled: boolean | undefined;
    link.addEventListener("click", (event) => {
      handled = event.defaultPrevented;
      event.preventDefault();
    });
    link.dispatchEvent(new MouseEvent("click", { button: 0, cancelable: true }));
    expect(link.target).toBe("_blank");
    expect(handled).toBe(false);
  });

  it("reads entities in text and addresses, but not in code", () => {
    const host = rendered("20&nbsp;&deg;C &amp; more, `&amp;` [x](https://example.com/?a=1&amp;b=2) &bogus; &lt;b&gt;");
    expect(host.textContent).toBe("20\u00a0°C & more, &amp; x &bogus; <b>");
    expect(host.querySelector("a")?.getAttribute("href")).toBe("https://example.com/?a=1&b=2");
    expect(host.querySelector("b")).toBeNull();
  });

  it.each(["https://example.com/?a=1&copy;x", "<https://example.com/?a=1&copy;x>"])("takes %s as it stands", (text) => {
    const link = rendered(text).querySelector("a")!;
    expect(link.getAttribute("href")).toBe("https://example.com/?a=1&copy;x");
    expect(link.textContent).toBe("https://example.com/?a=1&copy;x");
  });

  it.each(["javascript&#58;alert(1)", "&#47;&#47;example.com", "/&#47;example.com", "/&#92;example.com"])(
    "checks the address %s as it opens",
    (address) => {
      expect(rendered(`[x](${address}) ![y](${address})`).querySelector("a, img")).toBeNull();
    },
  );

  it("draws no link inside another", () => {
    const links = rendered("[Log <https://example.com>](/config/logs)").querySelectorAll("a");
    expect([...links].map((link) => [link.textContent, link.getAttribute("href")])).toEqual([
      ["Log https://example.com", "/config/logs"],
    ]);
  });

  it("shows text that only looks like the definition of a link", () => {
    expect(rendered("[ERROR]: Timeout").textContent).toBe("[ERROR]: Timeout");
    const lines = rendered("Lines:\n\n[WARN]: disk\n[WARN]: cpu").querySelectorAll("p");
    expect([...lines].map((line) => line.textContent)).toEqual(["Lines:", "[WARN]: disk", "[WARN]: cpu"]);
  });

  it("leaves out the definition of a link in the text", () => {
    const host = rendered(
      "[The door][Front  Door] and [log]\n\n[front door]: /lovelace/doors\n[log]: https://example.com/log",
    );
    expect(host.textContent).toBe("The door and log");
    expect(host.querySelectorAll("a")).toHaveLength(2);
  });

  it("counts a list from the number it starts with", () => {
    expect(rendered("0. a\n1. b").querySelector("ol")?.getAttribute("start")).toBe("0");
  });

  it("renders simple formatting tags, without their attributes and in each other", () => {
    const host = rendered('<b onclick="x">Door</b> <U>open</U>, CO<sub>2</sub> <i>a <s>b</s> **c**</i>');
    expect(host.textContent).toBe("Door open, CO2 a b c");
    expect(host.querySelector("b")?.attributes).toHaveLength(0);
    expect(host.querySelector("u")?.textContent).toBe("open");
    expect(host.querySelector("sub")?.textContent).toBe("2");
    expect(host.querySelector("i s")?.textContent).toBe("b");
    expect(host.querySelector("i strong")?.textContent).toBe("c");
  });

  it("keeps a formatting tag without its other half as text", () => {
    expect(rendered("a <b>b").textContent).toBe("a <b>b");
    expect(rendered("a</b> b").textContent).toBe("a</b> b");
    expect(rendered("<b-x>a</b>").textContent).toBe("<b-x>a</b>");
    const crossed = rendered("<b>a <i>b</b> c</i>");
    expect(crossed.querySelector("b")?.textContent).toBe("a <i>b");
    expect(crossed.textContent).toBe("a <i>b c</i>");
  });

  it("starts a new line where the text does", () => {
    const host = rendered("One\ntwo<br>three\n\nfour");
    expect(host.querySelectorAll("br")).toHaveLength(2);
    expect(host.querySelectorAll("p")).toHaveLength(2);
  });

  it("renders a table with its alignment and the Markdown in its cells", () => {
    const host = rendered("| kWh | Today |\n|---|--:|\n| Solar | **6.40** |\n| Battery | |");
    expect([...host.querySelectorAll("th")].map((cell) => cell.textContent)).toEqual(["kWh", "Today"]);
    const cells = [...host.querySelectorAll("td")];
    expect(cells.map((cell) => cell.textContent)).toEqual(["Solar", "6.40", "Battery", ""]);
    expect(cells[1].style.textAlign).toBe("right");
    expect(cells[1].querySelector("strong")).not.toBeNull();
  });

  it("renders headings below the title of the card, lists, quotes and code", () => {
    const host = rendered("## Backup\n\n- NAS\n- Cloud\n  - Berlin\n\n3. USB\n\n> Later\n\n---\n\n```\na <b>\n```");
    const heading = host.querySelector("[role=heading]");
    expect(heading?.textContent?.trim()).toBe("Backup");
    expect(heading?.getAttribute("aria-level")).toBe("5");
    expect(host.querySelectorAll("ul > li")).toHaveLength(3);
    expect(host.querySelector("ul ul li")?.textContent).toBe("Berlin");
    expect(host.querySelector("ol")?.getAttribute("start")).toBe("3");
    expect(host.querySelector("blockquote")?.textContent).toBe("Later");
    expect(host.querySelector("hr")).not.toBeNull();
    expect(host.querySelector("pre code")?.textContent).toBe("a <b>");
  });

  it("renders a task list with boxes nobody can tick", () => {
    const boxes = [...rendered("- [ ] Filter\n- [x] Salt").querySelectorAll("input")];
    expect(boxes.map((box) => [box.checked, box.disabled])).toEqual([
      [false, true],
      [true, true],
    ]);
  });
});

describe("a section to unfold", () => {
  const PLAN = "Before\n<details><summary>📅 *Plan*</summary>\n\n| Slot |\n|---|\n| 17:00 |\n\n</details>\n\nAfter";

  it("holds the blocks up to its end, closed", () => {
    const host = rendered(PLAN);
    const section = host.querySelector("details")!;
    expect(section.open).toBe(false);
    expect(section.querySelector("summary")?.textContent).toBe("📅 Plan");
    expect(section.querySelector("summary em")).not.toBeNull();
    expect(section.querySelector("td")?.textContent).toBe("17:00");
    expect([...host.children].map((child) => child.tagName)).toEqual(["P", "DETAILS", "P"]);
    expect(host.textContent).not.toContain("details>");
  });

  it("starts open when the notification says so", () => {
    expect(rendered("<details open><summary>Plan</summary>Text</details>").querySelector("details")!.open).toBe(true);
    expect(rendered('<details class="open">Text</details>').querySelector("details")!.open).toBe(false);
  });

  it("holds another one", () => {
    const host = rendered(
      "<details><summary>A</summary>\n\none\n\n<details><summary>B</summary>\n\ntwo\n\n</details>\n\n</details>\n\nend",
    );
    expect(host.querySelector("details details summary")?.textContent).toBe("B");
    expect(host.querySelector("details details p")?.textContent).toBe("two");
    expect(host.lastElementChild?.textContent).toBe("end");
  });

  it("ends with the text when its end is missing, and an end without a start is left out", () => {
    expect(rendered("<details><summary>A</summary>\n\none").querySelector("details p")?.textContent).toBe("one");
    expect(rendered("one\n\n</details>\n\ntwo").textContent).toBe("onetwo");
  });

  it.each([
    ["a line of text", "Text</details>", "Text"],
    ["a list", "- a\n- b</details>", "ab"],
    ["a quote", "> a</details>", "a"],
  ])("ends at the end of %s", (_, last, content) => {
    const host = rendered(`<details><summary>P</summary>\n\n${last}\n\nAfter`);
    const words = (element: Element) => element.textContent!.replace(/\s+/g, "");
    expect(words(host.querySelector("details")!)).toBe(`P${content}`);
    expect(host.lastElementChild?.tagName).toBe("P");
    expect(words(host.lastElementChild!)).toBe("After");
  });

  it("starts in the middle of a line", () => {
    const host = rendered("See <details><summary>P</summary>x</details> end");
    expect([...host.children].map((child) => child.tagName)).toEqual(["P", "DETAILS", "P"]);
    expect(host.querySelector("details p")?.textContent).toBe("x");
    const bold = rendered("**A**<details><summary>P</summary>\n\nx\n\n</details>");
    expect(bold.querySelector("p strong")?.textContent).toBe("A");
    expect(bold.querySelector("details p")?.textContent).toBe("x");
  });

  it("keeps any other markup in it as text", () => {
    const host = rendered(
      '<details><summary><img src=x onerror=alert(1)></summary>\n\n<script>alert(1)</script>\n\n<div onclick="x">a</div>\n\n</details>',
    );
    expect(host.querySelector("img, script, div")).toBeNull();
    expect(host.textContent).toContain("<script>alert(1)</script>");
    expect(host.textContent).toContain("<img src=x onerror=alert(1)>");
  });
});

describe("nesting beyond any sense", () => {
  it.each([
    ["quotes", ">".repeat(500)],
    ["quotes the parser gives up on", ">".repeat(20000)],
    ["lists", "- ".repeat(200)],
    ["sections", "<details>\n\n".repeat(500)],
    ["styles", "<b>".repeat(500)],
    ["emphasis", "*a **b ".repeat(300)],
  ])("shows the text in %s", (_, open) => {
    expect(rendered(`${open}deep`).textContent).toContain("deep");
  });
});
