// Signs in to the local AIRA preview and screenshots pages, with headless Chrome via playwright-core (installed by setup.sh into
// $AIRA_RUN_DIR/pw, outside the project). Also reports the left rail's sections, or on a phone width whether the top bar's
// links fit or collapsed into the "Menu" button.
//
//   node .claude/skills/run-aira-hrms/driver.mjs [--width 1600] [--scale 2] [--height 900] [--dark] /dashboard /dashboard/employees ...
//   --height: viewport height; the app scrolls inside its own container, so a full-page shot needs a taller viewport, e.g. 2800.
//   --dark: the browser asks for the dark colour scheme.
//
// Screenshots land in $AIRA_RUN_DIR/shots (default $TMPDIR/aira-run/shots): <page>.png (viewport) and <page>-topbar.png (top 52px).
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const work = process.env.AIRA_RUN_DIR ?? join(process.env.TMPDIR ?? tmpdir(), "aira-run");
const { chromium } = createRequire(join(work, "pw", "package.json"))("playwright-core");

const args = process.argv.slice(2);
const option = (name, fallback) => {
  const at = args.indexOf(`--${name}`);
  if (at === -1) return fallback;
  const [, value] = args.splice(at, 2);
  return Number(value);
};
const flag = name => {
  const at = args.indexOf(`--${name}`);
  if (at === -1) return false;
  args.splice(at, 1);
  return true;
};
const isDark = flag("dark");
const width = option("width", 1600);
const scale = option("scale", 1);
const height = option("height", 900);
const pages = args.length ? args : ["/dashboard"];
const outDir = join(work, "shots");
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale, colorScheme: isDark ? "dark" : "light" });
await page.goto("http://localhost:3000/login", { waitUntil: "networkidle" });
await page.fill('input[type="email"], input[name="email"]', process.env.AIRA_EMAIL ?? "preview-admin@example.com");
await page.fill('input[type="password"]', process.env.AIRA_PASSWORD ?? "Preview@12345");
await page.keyboard.press("Enter");
await page.waitForURL(/dashboard/, { timeout: 60000 });

for (const path of pages) {
  await page.goto(`http://localhost:3000${path}`, { waitUntil: "networkidle" });
  await page.waitForTimeout(3000);   // charts and lists finish loading after networkidle
  const name = path.replace(/^\/+|\/+$/g, "").replace(/\//g, "_") || "root";
  await page.screenshot({ path: join(outDir, `${name}.png`) });
  await page.screenshot({ path: join(outDir, `${name}-topbar.png`), clip: { x: 0, y: 0, width, height: 52 } });
  const bar = await page.evaluate(() => {
    const nav = document.querySelector("nav.nav-desktop");
    const links = Array.from(nav?.children ?? []);
    return { room: nav?.parentElement?.clientWidth ?? 0, needed: links.reduce((sum, link) => sum + link.offsetWidth, 0), links: links.length };
  });
  // From 768px up the pages are in the left rail (components/dashboard/NavRail.tsx) and the top bar's links are hidden.
  const rail = await page.evaluate(() => {
    const element = document.querySelector("aside.navrail");
    return element && getComputedStyle(element).display !== "none" ? Array.from(element.querySelectorAll(".navrail-item span")).map(span => span.textContent) : null;
  });
  const verdict = bar.needed + 2 * Math.max(0, bar.links - 1) > bar.room ? "COLLAPSED into Menu" : "fits";
  const navText = rail ? `left rail: ${rail.join(", ")}` : `top bar ${verdict} (links need ${bar.needed}px of ${bar.room}px)`;
  console.log(`${path}  ->  ${join(outDir, `${name}.png`)}   ${navText}`);
}
await browser.close();
