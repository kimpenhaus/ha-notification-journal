import { createServer } from "node:http";
import { mkdir, readFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { chromium } from "playwright";
import sharp from "sharp";
import { pictures, shots } from "./shots.mjs";

const root = "/work";
// A Saturday afternoon: the mock data's "today" and the camera snapshots' timestamps.
const NOW = new Date("2026-11-21T16:40:00Z");
const types = { ".html": "text/html", ".js": "text/javascript", ".jpg": "image/jpeg", ".png": "image/png" };
const server = createServer(async (req, res) => {
  const path = join(root, new URL(req.url, "http://x").pathname);
  try {
    const body = await readFile(path);
    res.writeHead(200, { "Content-Type": types[extname(path)] ?? "application/octet-stream" });
    res.end(body);
  } catch {
    res.writeHead(404);
    res.end();
  }
}).listen(8080);

await mkdir(`${root}/raw`, { recursive: true });
const browser = await chromium.launch();
const errors = [];
const watch = (page, name) => {
  page.on("console", (msg) => msg.type() === "error" && errors.push(`${name}: ${msg.text()}`));
  page.on("pageerror", (err) => errors.push(`${name}: ${err.message}`));
};

/** The bottom of the last card or heading that fits into the viewport, so a shot never ends in the middle of one. */
const lastWholeCard = async (page) => {
  const height = page.viewportSize().height;
  const boxes = await page.locator("notification-journal-record, button.section").evaluateAll((items) =>
    items.map((item) => item.getBoundingClientRect()).filter((box) => box.height).map(({ top, bottom }) => ({ top, bottom })),
  );
  const fitting = boxes.map((box) => box.bottom).filter((bottom) => bottom <= height);
  if (!fitting.length) return height;
  const bottom = Math.max(...fitting);
  const next = Math.min(...boxes.map((box) => box.top).filter((top) => top > bottom));
  return Math.min(bottom + 24, next - 1);
};

async function shot(name, query, viewport, actions = async () => {}, bottom = lastWholeCard) {
  const page = await browser.newPage({ viewport, deviceScaleFactor: 2 });
  watch(page, name);
  await page.clock.setFixedTime(NOW);
  await page.goto(`http://localhost:8080/readme.html?${query}`);
  await page.waitForSelector("notification-journal-record");
  await page.evaluate(() => document.fonts.ready);
  await actions(page);
  await page.waitForTimeout(400);
  const height = bottom ? Math.ceil(await bottom(page)) : viewport.height;
  await page.screenshot({ path: `${root}/raw/${name}.png`, clip: { x: 0, y: 0, width: viewport.width, height }, animations: "disabled" });
  await page.close();
}

// The #stage of a page once it is ready, quantised to a palette to keep the repository small; an error of the page
// stops the run at once, as the page would never get ready.
async function frame(name, url, deviceScaleFactor = 1.25) {
  const page = await browser.newPage({ viewport: { width: 1800, height: 1400 }, deviceScaleFactor });
  watch(page, name);
  const failed = new Promise((_, reject) => page.once("pageerror", (error) => reject(new Error(`${name}: ${error.message}`))));
  failed.catch(() => {});
  await page.goto(`http://localhost:8080/${url}`);
  await Promise.race([page.waitForSelector("body[data-ready]"), failed]);
  const png = await page.locator("#stage").screenshot({ omitBackground: true });
  await sharp(png).png({ palette: true, quality: 90, effort: 10 }).toFile(`${root}/out/${name}.png`);
  await page.close();
}

// render.sh <name>… passes the names in PICTURES. A name selects the pictures and shots it starts; every picture built
// from a selected shot is rendered again with it, so the hero never keeps an old timeline.
const only = (process.env.PICTURES ?? "").split(/\s+/).filter(Boolean);
for (const { name, a, b } of pictures) {
  const missing = [a, b].filter((key) => key && !shots[key]);
  if (missing.length) throw new Error(`picture ${name} names no shot ${missing.join(", ")} in shots.mjs`);
}
const matches = (name) => !only.length || only.some((prefix) => name.startsWith(prefix));
const selected = new Set([
  ...Object.keys(shots).filter(matches),
  ...pictures.filter((picture) => matches(picture.name)).flatMap((picture) => [picture.a, picture.b]),
]);
selected.delete(undefined);
const wanted = pictures.filter(
  (picture) => matches(picture.name) || selected.has(picture.a) || selected.has(picture.b),
);
if (!wanted.length) {
  const names = [...pictures.map((picture) => picture.name), ...Object.keys(shots)];
  console.error(`no picture or shot matches ${only.join(" ")}; the names are: ${names.join(" ")}`);
  process.exit(1);
}

const themes = ["light", "dark"];
for (const theme of themes) {
  const made = wanted.filter((picture) => (picture.themes ?? themes).includes(theme));
  for (const name of new Set(made.flatMap((picture) => [picture.a, picture.b].filter(Boolean)))) {
    const { viewport, actions, query, bottom } = shots[name];
    await shot(
      `${name}-${theme}`,
      `lang=en&theme=${theme}${query ? `&${query}` : ""}`,
      viewport,
      actions,
      bottom,
    );
  }
  for (const { name, page, layout, a, b, scale } of made) {
    await frame(
      `${name}-${theme}`,
      `${page ?? `frame.html?layout=${layout}&a=${a}-${theme}${b ? `&b=${b}-${theme}` : ""}`}&theme=${theme}`,
      scale,
    );
  }
}
console.log(errors.length ? errors.join("\n") : "no console errors");
await browser.close();
server.close();
// The panel must render the made-up data without an error, or the pictures may show a broken state.
if (errors.length) process.exit(1);
