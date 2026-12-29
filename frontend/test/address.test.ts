import { afterEach, describe, expect, it } from "vitest";

import { followInternal, isInternal, isPublic, safeUrl } from "../src/address";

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

describe("isPublic", () => {
  it.each([
    "/local/door.jpg",
    "/api/image/serve/1a2b/512x512",
    "https://example.com/media/door.jpg",
    "http://192.168.1.6:5000/api/events/1/snapshot.jpg",
    "http://192.168.1.5:8123/local/door.jpg",
  ])("accepts %s", (address) => {
    expect(isPublic(address)).toBe(true);
  });

  it.each([
    "/api/camera_proxy/camera.door",
    "/media/local/door.jpg",
    "/local/../api/camera_proxy/camera.door",
    "/local/%2e%2e/api/camera_proxy/camera.door",
    "http://192.168.1.5:8123/api/camera_proxy/camera.door",
    "http://192.168.1.5:8123/api/camera_proxy_stream/camera.door",
    "http://192.168.1.5:8123/api/image_proxy/image.door",
    "https://example.com/api/media_player_proxy/media_player.tv",
    "http://192.168.1.5:8123/local/../media/local/door.jpg",
    "javascript:alert(1)",
  ])("refuses %s, which needs a login or is none to load", (address) => {
    expect(isPublic(address)).toBe(false);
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
