// Shared pieces for the payroll browser tests: the fictional accounts, saved logins, direct API calls and database checks.
// Database checks go through `manage.py e2e_payroll_data query ...` against the e2e database, never through the app's own API,
// so a screen that says "saved" is proved against what is really stored.

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test as base, expect, type APIRequestContext, type Browser, type Locator, type Page } from "@playwright/test";

export const PASSWORD = "E2eTest#123";
export const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:3100";
const BACKEND_DIR = path.resolve(__dirname, "../../backend");
export const PROJECT_PYTHON = path.join(BACKEND_DIR, "H", "Scripts", "python.exe");   // the project virtualenv, never the global Python
const AUTH_DIR = path.resolve(__dirname, ".auth");

export type Who = "admin" | "admin2" | "approver" | "approver2" | "approveronly" | "hr" | "employee" | "nopayroll" | "taxhr" | "taxemp" | "both" | "super";
export const emailOf = (who: Who): string => `e2e-${who}@e2e.example.com`;
export const SETUP_URL = "/dashboard/payroll/setup";

function databaseUrl(): string {
  // E2E_DATABASE_URL wins, so the tests never depend on which database backend/.env currently points at.
  const text = readFileSync(path.join(BACKEND_DIR, ".env"), "utf8");
  const line = text.split(/\r?\n/).find(item => item.startsWith("DATABASE_URL"));
  const fromFile = (line ?? "").split("=").slice(1).join("=").trim();
  const url = process.env.E2E_DATABASE_URL ?? (fromFile.endsWith("hrms_dev") ? `${fromFile.slice(0, -"hrms_dev".length)}hrms_e2e` : fromFile);
  // The tests wipe and reload payroll data: refuse any database that is not a throwaway e2e one.
  if (!/\/[^/?]*e2e[^/?]*(\?|$)/.test(url)) throw new Error("Refusing to run the e2e tests: the database name must contain 'e2e'. Set E2E_DATABASE_URL.");
  return url;
}

function manage(...args: string[]): string {
  return execFileSync(PROJECT_PYTHON, ["manage.py", "e2e_payroll_data", ...args], {
    cwd: BACKEND_DIR, encoding: "utf8", env: { ...process.env, DATABASE_URL: databaseUrl() },
  });
}

/** Everything the screens show comes from the database; this reads it back (JSON) for the check. */
export function dbQuery<T>(what: string, ...args: string[]): T {
  const lines = manage("query", what, ...args).trim().split(/\r?\n/);
  return JSON.parse(lines[lines.length - 1]) as T;
}
export const resetAll = (): string => manage("reset");
export const loadBase = (): string => manage("load");          // safe to repeat: adds only what is missing
export const clearPayroll = (): string => manage("clear-payroll");
export const loadTax = (): string => manage("load-tax");
export const loadLive = (): string => manage("load-live");
export const loadAccounting = (): string => manage("load-accounting");

export interface SlipRow {
  status: string; payment_days: string; total_working_days: string; gross: string; deductions: string; net: string;
  lines: Record<string, string>; is_shadow: boolean; id: string;
}
export interface EntryRow { id: string; status: string; total: number; created: number; failed: number; prepared_by: string; submitted_by: string; cancel_reason: string }

/** A page already signed in as `who` (the login is saved once by globalSetup). */
export async function pageAs(browser: Browser, who: Who, viewport = { width: 1440, height: 900 }): Promise<Page> {
  const context = await browser.newContext({ storageState: path.join(AUTH_DIR, `${who}.json`), viewport });
  return context.newPage();
}

export async function loginThroughScreen(page: Page, who: Who): Promise<void> {
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    await page.goto("/login", { waitUntil: "domcontentloaded" });
    await page.waitForSelector('input[type="password"]', { timeout: 120_000 }).catch(() => undefined);   // the first page after a restart can take long to build
    if (!(await page.locator('input[type="password"]').count())) continue;
    await page.waitForTimeout(3000);                         // let the page finish loading its scripts before typing
    await page.locator("input:visible").first().fill(emailOf(who));
    await page.locator('input[type="password"]').first().fill(PASSWORD);
    await page.locator('button[type="submit"]').first().click();
    await page.waitForURL(url => !url.pathname.startsWith("/login"), { timeout: 45_000 }).catch(() => undefined);
    if (!page.url().includes("/login")) return;
  }
  throw new Error(`Could not sign in as ${who}`);
}

/** Signs in now (for a person created after the global setup ran) and returns their page. */
export async function loginNow(browser: Browser, who: Who): Promise<Page> {
  const context = await browser.newContext({ baseURL: BASE_URL, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await loginThroughScreen(page, who);
  return page;
}

/** The signed-in browser session as an API client, to call the server directly (checks that blocked actions are refused by the SERVER). */
export async function apiAs(browser: Browser, who: Who): Promise<APIRequestContext> {
  const context = await browser.newContext({ storageState: path.join(AUTH_DIR, `${who}.json`), baseURL: BASE_URL });
  return context.request;
}

export async function openSetup(page: Page, tab: string): Promise<void> {
  await page.goto(SETUP_URL, { waitUntil: "domcontentloaded" });
  const button = page.getByRole("button", { name: tab, exact: true });
  await button.waitFor();
  const gotIt = page.getByRole("button", { name: "Got it" });
  if (await gotIt.isVisible().catch(() => false)) await gotIt.click();
  // The first clicks can land before the page has finished loading its scripts, so click until the tab is really selected.
  for (let attempt = 0; attempt < 8; attempt += 1) {
    await button.click();
    if ((await button.getAttribute("aria-pressed")) === "true") return;
    await page.waitForTimeout(1000);
  }
  throw new Error(`The "${tab}" tab did not open`);
}

/** Picks an employee in the searchable dropdown (a button that opens a search box and a list). */
export async function pickEmployee(page: Page, code: string, scope?: Locator): Promise<void> {
  const root = scope ?? page;
  await root.getByRole("button", { name: "Select an employee" }).click();
  await page.locator('input.finput[placeholder="Search…"]').fill(code);
  await page.getByText(`(${code})`).first().click();
}

/** The on-screen error box (not Next's hidden route announcer, which is also role=alert). */
export const alertOf = (page: Page) => page.locator('[role="alert"]:not([id])').first();

const loggedInAt: Partial<Record<Who, number>> = {};

/** Keeps every saved login fresh during a long run: signs in again through the screen when the last sign-in is older than 8 minutes. */
export async function ensureLogin(browser: Browser, who: Who): Promise<void> {
  const file = path.join(AUTH_DIR, `${who}.json`);
  // The access token lasts 15 minutes and direct API calls do not renew it, so sign in again before it can run out mid-test.
  if (Date.now() - (loggedInAt[who] ?? 0) < 8 * 60_000) return;
  const fresh = await browser.newContext({ baseURL: BASE_URL });
  await loginThroughScreen(await fresh.newPage(), who);
  await fresh.storageState({ path: file });
  await fresh.close();
  loggedInAt[who] = Date.now();
}

export const test = base.extend<{ as: (who: Who) => Promise<Page> }>({
  as: async ({ browser }, use) => {
    const pages: { page: Page; who: Who }[] = [];
    // eslint-disable-next-line react-hooks/rules-of-hooks -- `use` here is Playwright's fixture callback, not a React hook
    await use(async who => { await ensureLogin(browser, who); const page = await pageAs(browser, who); pages.push({ page, who }); return page; });
    for (const { page, who } of pages) {
      await page.context().storageState({ path: path.join(AUTH_DIR, `${who}.json`) }).catch(() => undefined);   // keep the newest tokens
      await page.context().close();
    }
  },
});
export { expect };

/** Types an ISO date ("2026-04-30") into a date field, which the app shows and accepts as DD-MM-YYYY. */
export async function fillDate(field: Locator, isoDate: string): Promise<void> {
  const [year, month, day] = isoDate.split("-");
  await field.fill(`${day}-${month}-${year}`);
}
