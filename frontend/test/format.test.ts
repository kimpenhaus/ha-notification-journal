import { describe, expect, it } from "vitest";

import {
  channelLabel,
  dayKey,
  dayLabel,
  decimalComma,
  initials,
  percentText,
  shortDateTimeText,
  timeText,
  zoneName,
  type Clock,
} from "../src/format";
import { localizer } from "../src/localize";

const BERLIN: Clock = { language: "de", timeZone: "Europe/Berlin" };
const NEW_YORK: Clock = { language: "en", timeZone: "America/New_York" };

describe("decimalComma", () => {
  it.each([
    ["en", undefined, false],
    ["de", undefined, true],
    ["en", "decimal_comma", true],
    ["de", "comma_decimal", false],
    ["de", "language", true],
    ["en", "space_comma", true],
    ["de", "quote_decimal", false],
  ])("%s with the number format %s: %s", (language, numberFormat, comma) => {
    expect(decimalComma(language, numberFormat)).toBe(comma);
  });
});

describe("percentText", () => {
  it("rounds to whole percent", () => {
    expect(percentText("en", 1, 3)).toBe("33 %");
  });

  it("shows a dash without a total", () => {
    expect(percentText("en", 0, 0)).toBe("–");
  });
});

describe("dayKey", () => {
  it("is the day in the clock's time zone", () => {
    const late = "2026-11-21T23:30:00+00:00";
    expect(dayKey(BERLIN, late)).toBe("2026-11-22");
    expect(dayKey(NEW_YORK, late)).toBe("2026-11-21");
  });
});

describe("dayLabel", () => {
  const now = new Date("2026-11-21T15:40:00Z");

  it("says today and yesterday", () => {
    expect(dayLabel(BERLIN, localizer("en"), "2026-11-21", now)).toBe("Today");
    expect(dayLabel(BERLIN, localizer("en"), "2026-11-20", now)).toBe("Yesterday");
  });

  it("names an earlier day of this year without its year, one of an earlier year with it", () => {
    expect(dayLabel(NEW_YORK, localizer("en"), "2026-11-02", now)).toBe("Monday, November 2");
    expect(dayLabel(NEW_YORK, localizer("en"), "2025-11-02", now)).toBe("Sunday, November 2, 2025");
  });
});

describe("times", () => {
  const iso = "2026-11-21T15:40:05+00:00";

  it("shows the time in the clock's time zone", () => {
    expect(timeText(BERLIN, iso)).toBe("16:40");
    expect(timeText(BERLIN, iso, true)).toBe("16:40:05");
    expect(shortDateTimeText(BERLIN, iso)).toBe("21.11., 16:40");
  });

  it("names the clock's time zone, or the browser's", () => {
    expect(zoneName(BERLIN)).toBe("Europe/Berlin");
    expect(zoneName({ language: "en", timeZone: undefined })).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
  });
});

describe("channelLabel", () => {
  it("drops the notify domain only", () => {
    expect(channelLabel("notify.mobile_app_phone_a")).toBe("mobile_app_phone_a");
    expect(channelLabel("persistent_notification")).toBe("persistent_notification");
  });
});

describe("initials", () => {
  it.each([
    ["Alex", "A"],
    ["sam river", "SR"],
    ["  Kim  Lee  Park ", "KL"],
  ])("of %j are %s", (name, letters) => {
    expect(initials(name)).toBe(letters);
  });
});
