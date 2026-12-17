// Looks: every Payroll setup tab in light and dark, on a desktop and a phone width. Each page is saved as a screenshot
// (e2e/.results/shots) and checked for sideways scrolling and cut-off buttons; then every tab is read in Hindi to find text that was
// never translated.
import { mkdirSync } from "node:fs";
import path from "node:path";
import type { Browser, BrowserContext, Page } from "@playwright/test";
import { ensureLogin, expect, openSetup, test } from "./helpers";

const TABS = ["Salary components", "Salary structures", "Assignments", "Payroll periods", "Income tax slabs", "Salary slips", "Payroll entry", "Tax inputs",
  "Additional salary", "Shadow comparison", "CTC conversion", "Settings"];
const SHOTS = path.resolve(__dirname, ".results", "shots");
const SIZES = { desktop: { width: 1440, height: 900 }, phone: { width: 390, height: 844 } } as const;
const AUTH_FILE = path.resolve(__dirname, ".auth", "admin.json");
const slug = (text: string): string => text.toLowerCase().replace(/[^a-z0-9]+/g, "-");

/** A fresh admin session for one test: signs in again when the saved login is old, and the newest tokens are saved when the test ends. */
async function adminContext(browser: Browser, viewport: { width: number; height: number }): Promise<BrowserContext> {
  await ensureLogin(browser, "admin");
  return browser.newContext({ storageState: AUTH_FILE, viewport });
}

async function closeAndSave(context: BrowserContext): Promise<void> {
  await context.storageState({ path: AUTH_FILE }).catch(() => undefined);
  await context.close();
}

async function openTab(page: Page, tab: string): Promise<void> {
  if (page.viewportSize()!.width < 600) {
    // On a phone the tab strip wraps; open the page, then press the tab button (scrolled into view by the click).
    await openSetup(page, tab);
    return;
  }
  await openSetup(page, tab);
}

async function problems(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const found: string[] = [];
    if (document.documentElement.scrollWidth > window.innerWidth + 2) found.push(`page scrolls sideways (${document.documentElement.scrollWidth} > ${window.innerWidth})`);
    for (const element of Array.from(document.querySelectorAll("button, label, h1, h2, h3"))) {
      const box = element as HTMLElement;
      if (box.offsetParent !== null && box.scrollWidth > box.clientWidth + 2 && getComputedStyle(box).overflow !== "visible" && !box.textContent?.includes("…")) {
        found.push(`cut off: "${(box.textContent ?? "").trim().slice(0, 40)}"`);
      }
    }
    return found;
  });
}

for (const theme of ["light", "dark"] as const) {
  for (const [sizeName, viewport] of Object.entries(SIZES)) {
    test(`every tab looks right in ${theme} mode at ${sizeName} width`, async ({ browser }) => {
      mkdirSync(SHOTS, { recursive: true });
      const context = await adminContext(browser, viewport);
      await context.addInitScript(value => localStorage.setItem("aira-theme", value), JSON.stringify({ mode: theme, accent: "royal", style: "classic", custom: {} }));
      const page = await context.newPage();
      const wrong: string[] = [];
      for (const tab of TABS) {
        await openTab(page, tab);
        await page.waitForTimeout(1200);
        await page.screenshot({ path: path.join(SHOTS, `${theme}-${sizeName}-${slug(tab)}.png`), fullPage: true });
        expect(await page.evaluate(() => document.documentElement.getAttribute("data-theme"))).toBe(theme);
        wrong.push(...(await problems(page)).map(item => `${tab}: ${item}`));
      }
      await closeAndSave(context);
      expect(wrong).toEqual([]);
    });
  }
}

test("in Hindi no tab shows untranslated interface text", async ({ browser }) => {
  const context = await adminContext(browser, SIZES.desktop);
  await context.addInitScript(() => localStorage.setItem("aira-language", "hi"));
  const page = await context.newPage();
  const english: string[] = [];
  for (const tab of TABS) {
    await page.goto("/dashboard/payroll/setup", { waitUntil: "domcontentloaded" });
    await page.locator(".seg button").first().waitFor();
    const tabButton = page.locator(".seg button").nth(TABS.indexOf(tab));          // the tab strip keeps this order in every language
    for (let attempt = 0; attempt < 6 && (await tabButton.getAttribute("aria-pressed")) !== "true"; attempt += 1) { await tabButton.click(); await page.waitForTimeout(800); }
    await page.waitForTimeout(1200);
    const texts = await page.evaluate(() => Array.from(document.querySelectorAll(".page button, .page th, .page label, .page h1, .page h2, .page h3, .page .lede, .page .sechead, .page .hint"))
      .map(element => (element.textContent ?? "").trim()).filter(Boolean));
    for (const text of texts) {
      if (/^[A-Za-z][A-Za-z0-9 ,.'’()/&:+%-]{3,}$/.test(text) && !/^(E2E|BASIC|HRA|SPECIAL|PF|BONUS|SAL|TDS|CSV|PDF)/.test(text)) english.push(`${tab}: ${text}`);
    }
  }
  await closeAndSave(context);
  expect([...new Set(english)]).toEqual([]);
});
