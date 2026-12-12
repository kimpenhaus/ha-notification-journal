import { describe, expect, it, vi } from "vitest";

import { errorMessage, showWhenReady, store, stored } from "../src/util";

describe("stored and store", () => {
  it("keeps a value for the next visit", () => {
    store("notification_journal.test", "origin");
    expect(stored("notification_journal.test")).toBe("origin");
  });

  it("goes on without storage", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    expect(() => store("notification_journal.blocked", "origin")).not.toThrow();
    expect(stored("notification_journal.blocked")).toBeNull();
  });
});

describe("errorMessage", () => {
  it.each([
    [{ code: "not_found", message: "Notification not found" }, "Notification not found"],
    [new Error("Connection lost"), "Connection lost"],
    ["timeout", "timeout"],
    [undefined, "undefined"],
  ])("reads %j as %s", (error, message) => {
    expect(errorMessage(error)).toBe(message);
  });
});

describe("showWhenReady", () => {
  it("opens a dialog still on the page once the host rendered", async () => {
    const dialog = document.createElement("dialog");
    document.body.append(dialog);
    const showModal = vi.spyOn(dialog, "showModal").mockImplementation(() => {
      dialog.setAttribute("open", "");
    });
    const rendered = Promise.resolve();
    showWhenReady({ updateComplete: rendered }, dialog);
    expect(showModal).not.toHaveBeenCalled();
    await rendered;
    expect(showModal).toHaveBeenCalledOnce();
    dialog.remove();
  });

  it("leaves a dialog alone that left the page meanwhile", async () => {
    const dialog = document.createElement("dialog");
    const showModal = vi.spyOn(dialog, "showModal");
    const rendered = Promise.resolve();
    showWhenReady({ updateComplete: rendered }, dialog);
    await rendered;
    expect(showModal).not.toHaveBeenCalled();
  });
});
