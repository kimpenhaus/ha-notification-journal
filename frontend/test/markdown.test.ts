import { render } from "lit";
import { afterEach, describe, expect, it } from "vitest";

import { followInternal, inline, isInternal, safeUrl } from "../src/markdown";

function rendered(text: string): HTMLElement {
  const host = document.createElement("div");
  render(inline(text), host);
  return host;
}

describe("isInternal", () => {
  it.each(["/lovelace/0", "/config/automation/trace/washer?run_id=1", "/"])("accepts the path %s", (path) => {
    expect(isInternal(path)).toBe(true);
  });

  it.each(["//example.com/x", "/\\example.com/x", "/config\n/x", "/con\tfig", "config/x", "https://example.com"])(
    "refuses %j, which leaves this Home Assistant or is no path",
    (path) => {
      expect(isInternal(path)).toBe(false);
    },
  );
});

describe("safeUrl", () => {
  it.each(["/media/local/a.jpg", "https://example.com/a.jpg", "HTTP://example.com/a.jpg"])("keeps %s", (address) => {
    expect(safeUrl(address)).toBe(address);
  });

  it.each(["javascript:alert(1)", "data:text/html,x", "//example.com/a.jpg", "ftp://example.com/a", 42, null])(
    "drops %j",
    (address) => {
      expect(safeUrl(address)).toBeUndefined();
    },
  );
});

describe("inline", () => {
  it("keeps plain text as it is, markup included", () => {
    const host = rendered("<b>Door</b> & window");
    expect(host.textContent).toBe("<b>Door</b> & window");
    expect(host.querySelector("b")).toBeNull();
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
});

describe("followInternal", () => {
  afterEach(() => {
    history.replaceState(null, "", "/");
  });

  function click(init: MouseEventInit = {}): { event: MouseEvent; changed: string[] } {
    const link = document.createElement("a");
    link.setAttribute("href", "/lovelace/cameras");
    const changed: string[] = [];
    const listener = () => changed.push(location.pathname);
    window.addEventListener("location-changed", listener);
    const event = new MouseEvent("click", { button: 0, cancelable: true, ...init });
    link.addEventListener("click", followInternal);
    link.dispatchEvent(event);
    window.removeEventListener("location-changed", listener);
    return { event, changed };
  }

  it("moves within Home Assistant's frontend instead of loading the page", () => {
    const { event, changed } = click();
    expect(event.defaultPrevented).toBe(true);
    expect(changed).toEqual(["/lovelace/cameras"]);
  });

  it.each([{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }])(
    "leaves a click with %j to the browser",
    (init) => {
      const { event, changed } = click(init);
      expect(event.defaultPrevented).toBe(false);
      expect(changed).toEqual([]);
    },
  );
});
