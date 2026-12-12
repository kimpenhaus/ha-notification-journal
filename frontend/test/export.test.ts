import { describe, expect, it } from "vitest";

import { exportFile, type ExportFormat } from "../src/export";
import { localizer } from "../src/localize";
import type { NotificationRecord } from "../src/types";
import { record, withApp } from "./records";

const NOW = new Date(2026, 10, 21, 16, 40);
const USERS = new Map([["user-sam", "Sam"]]);

const file = (format: ExportFormat, records: NotificationRecord[], separator: "," | ";" = ";") =>
  exportFile(format, records, USERS, localizer("en"), NOW, separator);

/** The cells of a CSV export by column, for records whose cells hold no separator, quote or line break. */
function cells(...records: NotificationRecord[]): Record<string, string>[] {
  const [header, ...rows] = file("csv", records)
    .content.slice(1)
    .trimEnd()
    .split("\r\n")
    .map((line) => line.split(";"));
  return rows.map((row) => Object.fromEntries(header!.map((name, index) => [name, row[index]!])));
}

describe("exportFile", () => {
  it("names the file after the time of the export", () => {
    expect(file("json", []).name).toBe("notification-journal-2026-11-21-1640.json");
  });

  it("writes JSON as the API returns the records", () => {
    const notification = record();
    const json = file("json", [notification]);
    expect(json.type).toBe("application/json");
    expect(JSON.parse(json.content)).toEqual({ exported: NOW.toISOString(), count: 1, records: [notification] });
  });

  it("writes CSV with a byte order mark, a header and one row per notification", () => {
    const csv = file("csv", [record(), record({ id: "second" })], ",");
    expect(csv.type).toBe("text/csv;charset=utf-8");
    expect(csv.content.startsWith("\uFEFFtime,status,title,message,")).toBe(true);
    expect(csv.content.endsWith("\r\n")).toBe(true);
    expect(csv.content.trimEnd().split("\r\n")).toHaveLength(3);
  });

  it("fills the columns from the record", () => {
    const [row] = cells(
      withApp(
        { tag: "laundry" },
        {
          status: "failed",
          group: "notify.family",
          inner_calls: [
            {
              channel: "notify.mobile_app_phone_b",
              recipients: [],
              context_id: "c",
              state: "failed",
              error: "Timeout",
            },
            { channel: "notify.mobile_app_phone_a", recipients: [], context_id: "c", state: "sent" },
          ],
          answers: [{ action: "DONE", time: "2026-11-21T15:45:00+00:00", user_id: "user-sam", reply_text: null }],
          status_by: {
            kind: "user",
            entity_id: null,
            name: null,
            trace_key: null,
            run_id: null,
            user_id: "user-sam",
          },
        },
      ),
    );
    expect(row).toMatchObject({
      status: "failed",
      group: "notify.family",
      recipients: "Alex",
      origin: "Washer done",
      origin_entity: "automation.washer_done",
      tag: "laundry",
      failed_calls: "notify.mobile_app_phone_b: Timeout",
      answers: "DONE (Sam, 2026-11-21T15:45:00+00:00)",
      status_by: "Sent by Sam",
      id: "01JNOTIFICATION",
    });
  });

  it("joins several recipients", () => {
    const sam = { kind: "person" as const, id: "person.sam", name: "Sam", picture: null, user_id: "user-sam" };
    const [alex] = record().recipients;
    expect(file("csv", [record({ recipients: [alex!, sam] })], ",").content).toContain(",Alex; Sam,");
  });

  it("writes an answer's reply in quotes", () => {
    const answer = { action: "REPLY", time: "2026-11-21T15:45:00+00:00", user_id: "user-sam", reply_text: "on my way" };
    expect(file("csv", [record({ answers: [answer] })]).content).toContain(
      ';"REPLY ""on my way"" (Sam, 2026-11-21T15:45:00+00:00)";',
    );
  });

  it("writes what was spoken for TTS as the message", () => {
    const [row] = cells(withApp({ tts_text: "Dinner is ready" }, { message: "TTS" }));
    expect(row!.message).toBe("Dinner is ready");
  });

  it("names someone it does not know who answered", () => {
    const [row] = cells(
      record({ answers: [{ action: "OPEN", time: "2026-11-21T15:45:00+00:00", user_id: null, reply_text: null }] }),
    );
    expect(row!.answers).toBe("OPEN (Someone, 2026-11-21T15:45:00+00:00)");
  });

  it.each(["=HYPERLINK(1)", "+1", "-1", "@SUM(A1)", "  =1", "\tx"])(
    "keeps a spreadsheet from reading %j as a formula",
    (title) => {
      expect(file("csv", [record({ title })]).content).toContain(`;'${title};`);
    },
  );

  it("quotes a cell with the separator, a quote or a line break", () => {
    const csv = file("csv", [record({ title: 'Say "hi"', message: "one; two\nthree" })]);
    expect(csv.content).toContain(';"Say ""hi""";"one; two\nthree";');
  });

  it("quotes a comma only when it separates by commas", () => {
    const notification = record({ title: "Laundry, kitchen" });
    expect(file("csv", [notification]).content).toContain(";Laundry, kitchen;");
    expect(file("csv", [notification], ",").content).toContain(',"Laundry, kitchen",');
  });
});
