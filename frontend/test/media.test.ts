import { describe, expect, it, vi } from "vitest";

import { appData, fileName, loadable, notificationMedia, notificationTag, signPath, spokenText } from "../src/media";
import type { HassConnection } from "../src/types";
import { record, withApp } from "./records";

describe("appData", () => {
  it.each([null, {}, { data: "text" }, { data: ["a"] }])("is empty for %j", (data) => {
    expect(appData(record({ data }))).toEqual({});
  });

  it("is the Companion app's own data", () => {
    expect(appData(withApp({ tag: "laundry" }))).toEqual({ tag: "laundry" });
  });
});

describe("notificationMedia", () => {
  it("reads image, video and audio", () => {
    const media = notificationMedia(
      withApp({ image: "/media/local/door.jpg", video: "https://example.com/door.mp4", audio: "/local/bell.mp3" }),
    );
    expect(media).toEqual({
      image: "/media/local/door.jpg",
      video: "https://example.com/door.mp4",
      audio: "/local/bell.mp3",
    });
  });

  it("leaves out an address the panel may not load", () => {
    expect(notificationMedia(withApp({ image: "javascript:void", video: "//example.com/a.mp4" }))).toEqual({
      image: undefined,
      video: undefined,
      audio: undefined,
    });
  });

  it.each([
    [{ url: "/media/local/clip", "content-type": "video/mp4" }, "video"],
    [{ url: "/media/local/clip", "content-type": "public.mpeg-4" }, "video"],
    [{ url: "/media/local/sound", "content-type": "mp3" }, "audio"],
    [{ url: "https://example.com/clip.MOV?token=x" }, "video"],
    [{ url: "/local/chime.ogg#start" }, "audio"],
    [{ url: "/local/snapshot" }, "image"],
  ])("reads the iOS attachment %j as %s", (attachment, kind) => {
    const media = notificationMedia(withApp({ attachment }));
    expect(media[kind as "image" | "video" | "audio"]).toBe(attachment.url);
  });

  it("keeps the image it was sent over the attachment's", () => {
    const media = notificationMedia(withApp({ image: "/local/a.jpg", attachment: { url: "/local/b.jpg" } }));
    expect(media.image).toBe("/local/a.jpg");
  });

  it("ignores an attachment it may not load", () => {
    expect(notificationMedia(withApp({ attachment: { url: "file:///etc/passwd" } })).image).toBeUndefined();
  });
});

describe("signPath", () => {
  it("asks Home Assistant to sign the path for an hour", async () => {
    const sendMessagePromise = vi.fn().mockResolvedValue({ path: "/local/a.jpg?authSig=x" });
    const connection = { sendMessagePromise } as unknown as HassConnection;
    expect(await signPath(connection, "/local/a.jpg")).toBe("/local/a.jpg?authSig=x");
    expect(sendMessagePromise).toHaveBeenCalledWith({ type: "auth/sign_path", path: "/local/a.jpg", expires: 3600 });
  });
});

describe("loadable", () => {
  it("loads an address as it is without a signer or from elsewhere", () => {
    const sign = vi.fn();
    expect(loadable("/local/unsigned.jpg", undefined)).toBe("/local/unsigned.jpg");
    expect(loadable("https://example.com/a.jpg", sign)).toBe("https://example.com/a.jpg");
    expect(sign).not.toHaveBeenCalled();
  });

  it("signs a path on this Home Assistant once and keeps it", async () => {
    const sign = vi.fn().mockResolvedValue("/local/kept.jpg?authSig=1");
    expect(await loadable("/local/kept.jpg", sign)).toBe("/local/kept.jpg?authSig=1");
    expect(loadable("/local/kept.jpg", sign)).toBe("/local/kept.jpg?authSig=1");
    expect(sign).toHaveBeenCalledOnce();
  });

  it("signs a full address of this Home Assistant by its path", async () => {
    const sign = vi.fn().mockResolvedValue("/api/camera_proxy/camera.door?authSig=1");
    const address = `${location.origin}/api/camera_proxy/camera.door`;
    expect(await loadable(address, sign)).toBe("/api/camera_proxy/camera.door?authSig=1");
    expect(sign).toHaveBeenCalledWith("/api/camera_proxy/camera.door");
  });

  it("signs again shortly before the signature expires", async () => {
    vi.useFakeTimers();
    try {
      const sign = vi
        .fn()
        .mockResolvedValueOnce("/local/old.jpg?authSig=1")
        .mockResolvedValueOnce("/local/old.jpg?authSig=2");
      expect(await loadable("/local/old.jpg", sign)).toBe("/local/old.jpg?authSig=1");
      vi.advanceTimersByTime(51 * 60 * 1000);
      expect(await loadable("/local/old.jpg", sign)).toBe("/local/old.jpg?authSig=2");
    } finally {
      vi.useRealTimers();
    }
  });

  it("loads the address unsigned when signing fails", async () => {
    const sign = vi.fn().mockRejectedValue(new Error("Unauthorized"));
    expect(await loadable("/local/refused.jpg", sign)).toBe("/local/refused.jpg");
  });
});

describe("spokenText", () => {
  it("is the text the Companion app spoke for TTS", () => {
    expect(spokenText(withApp({ tts_text: "Dinner is ready" }, { message: "TTS" }))).toBe("Dinner is ready");
  });

  it.each([
    withApp({ tts_text: "ignored" }, { message: "Dinner is ready" }),
    withApp({ tts_text: "" }, { message: "TTS" }),
    record({ message: "TTS" }),
  ])("is missing for a notification that spoke nothing", (notification) => {
    expect(spokenText(notification)).toBeUndefined();
  });
});

describe("notificationTag", () => {
  it.each([
    [{ tag: "laundry" }, "laundry"],
    [{ tag: "" }, undefined],
    [{ tag: 7 }, undefined],
    [{}, undefined],
  ])("reads %j as %s", (data, tag) => {
    expect(notificationTag(withApp(data))).toBe(tag);
  });
});

describe("fileName", () => {
  it.each([
    ["/media/local/front%20door.jpg?authSig=x", "front door.jpg"],
    ["https://example.com/a/b/clip.mp4#t=3", "clip.mp4"],
    ["/media/local/100%.jpg", "100%.jpg"],
    ["https://example.com/", "https://example.com/"],
  ])("names %s %s", (address, name) => {
    expect(fileName(address)).toBe(name);
  });
});
