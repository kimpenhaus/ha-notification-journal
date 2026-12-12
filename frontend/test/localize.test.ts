import { describe, expect, it, vi } from "vitest";

import { countText, localizer } from "../src/localize";
import en from "../src/translations/en.json";

vi.mock("translations:all", async () => ({
  default: {
    en: (await import("../src/translations/en.json")).default,
    de: { today: "Heute", count_one: "1 Benachrichtigung", count: "{count} Benachrichtigungen" },
    xx: { today: "Tänään", yesterday: "" },
  },
}));

describe("localizer", () => {
  it("speaks the language of the profile", () => {
    expect(localizer("xx")("today")).toBe("Tänään");
  });

  it("falls back from a region to its language", () => {
    expect(localizer("de-CH")("today")).toBe("Heute");
  });

  it("speaks English in a language it does not have", () => {
    expect(localizer("yy")("today")).toBe(en.today);
  });

  it("shows a text a translation leaves out or leaves empty in English", () => {
    const localize = localizer("xx");
    expect(localize("someone")).toBe(en.someone);
    expect(localize("yesterday")).toBe(en.yesterday);
  });

  it("shows a key it does not know as the key", () => {
    const localize = localizer("en") as (key: string) => string;
    expect(localize("status_from_a_newer_version")).toBe("status_from_a_newer_version");
  });

  it("fills in the values it is given and keeps the placeholders it is not", () => {
    const localize = localizer("en");
    expect(localize("origin_user", { name: "Sam" })).toBe("Sent by Sam");
    expect(localize("origin_user")).toBe(en.origin_user);
  });
});

describe("countText", () => {
  it.each([
    [0, "0 Benachrichtigungen"],
    [1, "1 Benachrichtigung"],
    [2, "2 Benachrichtigungen"],
  ])("says %i as %s", (count, text) => {
    expect(countText(localizer("de"), count, "count_one", "count")).toBe(text);
  });
});
