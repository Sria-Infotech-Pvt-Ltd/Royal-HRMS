// Exploratory pass: odd click orders a curious (or careless) person might try. Each test states what SHOULD happen; anything surprising
// that is not a failure is recorded as an "observation" annotation for the report.
import type { Page } from "@playwright/test";
import { fillDate, alertOf, clearPayroll, dbQuery, expect, openSetup, test } from "./helpers";

test.beforeAll(() => { clearPayroll(); });

const note = (description: string) => test.info().annotations.push({ type: "observation", description });
async function openEntryTab(page: Page): Promise<void> {
  await openSetup(page, "Payroll entry");
  await expect(page.locator("th", { hasText: /period/i }).or(page.getByText("No payroll entries yet."))).toBeVisible();
}
async function dates(page: Page, start: string, end: string): Promise<void> {
  await fillDate(page.getByLabel("Period start"), start);
  await fillDate(page.getByLabel("Period end"), end);
}

test("double-clicking Create entry makes one entry, not two", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await dates(page, "2026-05-01", "2026-05-31");
  await page.getByRole("button", { name: "Create entry" }).dblclick();
  await page.waitForTimeout(4000);
  expect(dbQuery<number>("entry_count")).toBe(1);
});

test("double-clicking Create slips creates each slip once", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await page.locator("tbody tr").first().click();
  await page.getByRole("button", { name: /Create slips|Resume slip creation/ }).dblclick();
  await expect(page.getByText(/employees done/)).toContainText(/\d+ \/ \d+ employees done/);
  await page.waitForTimeout(6000);
  const entry = dbQuery<{ created: number; failed: number; total: number }>("entry", "2026-05-01");
  expect(entry.created + entry.failed).toBe(entry.total);                                          // everyone processed once
  expect(dbQuery<number>("slip_count")).toBe(entry.created);                                       // no duplicate slips
});

test("refreshing the page keeps the entry; the browser Back button leaves the screen without errors", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await page.reload();
  await openEntryTab(page);
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.goBack();
  await page.waitForTimeout(1500);
  expect(await page.locator("body").innerText()).not.toMatch(/Application error|Something went wrong|Unhandled/i);
  await page.goForward();
  await page.waitForTimeout(1500);
  expect(await page.locator("body").innerText()).not.toMatch(/Application error|Something went wrong|Unhandled/i);
});

test("two tabs: cancelling in one, then pressing Create slips in the other, is refused politely", async ({ as }) => {
  const first = await as("admin");
  const second = await first.context().newPage();         // a real second tab: tabs share one set of cookies (a second browser context would hold a stale copy of the rotated refresh token)
  for (const page of [first, second]) { await openEntryTab(page); await page.locator("tbody tr").first().click(); await expect(page.getByText("Prepared by")).toBeVisible(); }
  // Make a fresh draft situation: cancel from the first tab, which frees nothing else.
  await first.getByRole("button", { name: "Cancel entry" }).click();
  await first.getByLabel("Reason for cancelling").fill("Two-tab test");
  await first.getByRole("button", { name: "Confirm cancel" }).click();
  await expect.poll(() => dbQuery<{ status: string }>("entry", "2026-05-01").status).toBe("cancelled");
  const retry = second.getByRole("button", { name: /Create slips|Resume slip creation|Retry failed/ });
  if (await retry.count()) {
    await retry.first().click();
    await expect(alertOf(second)).toContainText(/cancelled|cannot be created|already/i);
  } else {
    note("The second tab had no 'Create slips' button because the entry was already past that step (fine).");
  }
  expect(dbQuery<{ status: string }>("entry", "2026-05-01").status).toBe("cancelled");
});

test("two tabs editing the same component: the later save wins without a warning (observation)", async ({ as }) => {
  const first = await as("admin");
  const second = await first.context().newPage();         // a real second tab: tabs share one set of cookies (a second browser context would hold a stale copy of the rotated refresh token)
  for (const page of [first, second]) { await openSetup(page, "Salary components"); await page.getByText("Bonus", { exact: true }).first().click(); }
  await first.getByLabel("Name").fill("Bonus from tab one");
  await first.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => dbQuery<{ name: string }>("component", "BONUS").name).toBe("Bonus from tab one");
  await second.getByLabel("Name").fill("Bonus from tab two");
  await second.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => dbQuery<{ name: string }>("component", "BONUS").name).toBe("Bonus from tab two");
  note("Two people editing one salary component: the second save silently replaced the first (no 'changed by someone else' warning).");
});

test("pressing Save twice quickly on a component does not duplicate or break it", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary components");
  await page.getByText("Bonus from tab two", { exact: true }).first().click();
  await page.getByLabel("Name").fill("Bonus final");
  await page.getByRole("button", { name: "Save", exact: true }).dblclick();
  await expect.poll(() => dbQuery<{ name: string }>("component", "BONUS").name).toBe("Bonus final");
});
