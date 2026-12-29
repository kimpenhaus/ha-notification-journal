// The screenshots of the README and the user docs. A shot is the panel in one state, rendered for each theme; a
// picture frames one or two shots and becomes docs/screenshots/<name>-<theme>.png.

const group = async (page) => {
  await page.locator("button.more.details").first().click();
};
const byOrigin = async (page) => {
  await page.locator(".view button").nth(1).click();
  await page.waitForTimeout(300);
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("menuitem", { name: "Collapse all" }).click();
  await page.locator("button.section.group").nth(1).click();
};
const failed = async (page) => {
  await page.locator("select:has(option[value=failed])").selectOption("failed");
  await page.locator("notification-journal-record").nth(2).waitFor({ state: "detached" });
  await group(page);
};
const unconfirmed = async (page) => {
  await page.locator("select:has(option[value=unconfirmed])").selectOption("unconfirmed");
  await page.locator("notification-journal-record").nth(2).waitFor({ state: "detached" });
  await page.locator("button.more.details").nth(1).click();
};
const replaced = async (page) => {
  // The links are in the details: open them card by card until one links to the notifications it replaced.
  const records = page.locator("notification-journal-record");
  for (let index = 0; ; index++) {
    const toggle = records.nth(index).locator("button.more.details");
    await toggle.click();
    if (await records.nth(index).locator(".relation.earlier").count()) break;
    await toggle.click();
  }
  await page.locator(".relation.earlier").first().click();
  await page.locator(".card.highlighted").waitFor();
  // Until the list has scrolled there, within the moment the card stays highlighted.
  await page.waitForTimeout(800);
  // From the heading of its day, which the jump leaves cut under the toolbar.
  await page.locator(".card.highlighted").evaluate((card) => {
    let item = card.getRootNode().host;
    while (item && !item.matches(".day-row")) item = item.previousElementSibling;
    item?.scrollIntoView({ block: "start" });
  });
};
const withdrawn = async (page) => {
  const card = page.locator("notification-journal-record", { hasText: "Doorbell" });
  await card.locator("button.more.details").click();
  await card.evaluate((element) => element.scrollIntoView({ block: "start" }));
};
const formatted = async (page) => {
  await page.locator("notification-journal-record summary").first().click();
};
const sendMenu = async (page) => {
  await page.locator(".more-targets").first().click();
  await page.getByRole("menuitem", { name: "To the same recipients" }).waitFor();
};
const sendConfirm = async (page) => {
  await page.locator(".send > button").first().click();
  await page.locator(".confirm").first().waitFor();
};
const sendTo = async (page) => {
  await sendMenu(page);
  await page.getByRole("menuitem", { name: "Send to others …" }).click();
  await page.waitForSelector("notification-journal-send dialog[open] section");
  const name = page.locator(".name", { hasText: /^\s*family\s*$/ });
  await page.locator("notification-journal-send label.option", { has: name }).first().click();
  await page.locator("notification-journal-send label.option", { hasText: "Kitchen speaker" }).click();
};
const menu = async (page) => {
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("menuitem").first().waitFor();
};
const selecting = async (page) => {
  await menu(page);
  await page.getByRole("menuitem", { name: "Select" }).click();
  await page.locator("notification-journal-record h3").nth(0).click();
  await page.locator("notification-journal-record h3").nth(1).click();
};
const statistics = async (page) => {
  await page.locator('button[title="Statistics"]').click();
  await page.waitForSelector("notification-journal-statistics .stats");
  await page.locator("notification-journal-statistics .hit").nth(5).hover();
};
const statisticsEnd = async (page) => {
  const box = await page.locator("notification-journal-statistics .stats").boundingBox();
  return box.y + box.height + 32;
};

/**
 * Each shot: the viewport, the clicks that bring the panel into the state shown (`actions`), extra query parameters
 * for readme.html (`query`), and where it ends (`bottom`): the last whole card by default, a function, or null for
 * the whole viewport.
 */
export const shots = {
  timeline: { viewport: { width: 1280, height: 1250 } },
  automations: { viewport: { width: 1280, height: 1100 }, actions: byOrigin },
  failed: { viewport: { width: 1280, height: 1500 }, actions: failed },
  unconfirmed: { viewport: { width: 1280, height: 1250 }, actions: unconfirmed },
  replaced: { viewport: { width: 1280, height: 900 }, actions: replaced },
  withdrawn: { viewport: { width: 1280, height: 1000 }, actions: withdrawn },
  formatted: { viewport: { width: 1280, height: 1000 }, query: "extra=formatted", actions: formatted },
  hidden: { viewport: { width: 1280, height: 800 }, query: "extra=hidden" },
  send: { viewport: { width: 1280, height: 1000 }, actions: sendTo, bottom: null },
  "send-menu": { viewport: { width: 1280, height: 1250 }, actions: sendMenu },
  "send-confirm": { viewport: { width: 1280, height: 1250 }, actions: sendConfirm },
  menu: { viewport: { width: 1280, height: 560 }, actions: menu, bottom: null },
  select: { viewport: { width: 1280, height: 1000 }, actions: selecting },
  statistics: { viewport: { width: 1280, height: 1400 }, actions: statistics, bottom: statisticsEnd },
  mobile: { viewport: { width: 390, height: 844 }, query: "narrow=1", bottom: null },
};

/**
 * Each picture: a layout of frame.html with its shots (`a`, `b`), or a `page` of its own drawn without shots, the themes
 * it is made in (both by default) and its scale (1.25 by default, sharp enough for a retina display).
 */
export const pictures = [
  { name: "hero-default", layout: "hero", a: "timeline", b: "mobile" },
  ...["timeline", "automations", "failed", "unconfirmed", "replaced", "withdrawn", "formatted", "hidden", "send", "send-menu", "send-confirm", "menu", "select", "statistics"].map(
    (view) => ({
      name: `${view}-default`,
      layout: "window",
      a: view,
    }),
  ),
  // GitHub shows the social preview at 1280 × 640, in one variant for every colour scheme, and takes it only by
  // hand, under Settings → General; dark, as every picture where the reader's scheme cannot choose; rendered at
  // twice that size, as the hero is scaled down to well under half in it and would blur.
  { name: "social-preview-default", layout: "social", a: "timeline", b: "mobile", themes: ["dark"], scale: 2 },
  // The data model in docs/development/database.md; its small monospace names need the larger scale to stay sharp at its width there.
  ...["tables", "record", "example"].map((view) => ({
    name: `data-model-${view}-default`,
    page: `data-model.html?view=${view}`,
    scale: 1.5,
  })),
];
