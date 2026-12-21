// Payroll entry (bulk run) through the screen: the pre-run report, validation, a run with one failed employee, the confirmation to
// leave them out, maker-checker on submit and cancel, and every generated slip checked against figures worked out in expected.ts.
import type { Page } from "@playwright/test";
import { APRIL, APRIL_END, APRIL_START, NO_ASSIGNMENT, close } from "./expected";
import { fillDate, alertOf, clearPayroll, dbQuery, expect, openSetup, test, type EntryRow, type SlipRow } from "./helpers";

async function openEntryTab(page: Page): Promise<void> {
  await openSetup(page, "Payroll entry");
  await expect(page.locator("th", { hasText: /period/i }).or(page.getByText("No payroll entries yet."))).toBeVisible();
}

async function fillPeriod(page: Page, start: string, end: string): Promise<void> {
  await fillDate(page.getByLabel("Period start"), start);
  await fillDate(page.getByLabel("Period end"), end);
}

/** Opens an entry from the list. The first click can land before the page is interactive, so click again until the detail shows. */
async function openEntry(page: Page, status: RegExp): Promise<void> {
  await expect(async () => {
    await page.locator("tbody tr").filter({ hasText: status }).first().click();
    await expect(page.getByText("Prepared by")).toBeVisible({ timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
}

const chipFor = (page: Page, title: string) => page.locator("div").filter({ has: page.getByText(title, { exact: true }) }).last().locator(".chip").first();

test.describe.configure({ mode: "serial" });
test.beforeAll(() => { if (!process.env.E2E_KEEP) clearPayroll(); });   // E2E_KEEP=1 re-runs later tests on the data left by earlier ones

test("pre-run report lists codes and counts only, before any slip exists", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await fillPeriod(page, APRIL_START, APRIL_END);
  await page.getByRole("button", { name: "Run pre-run check" }).click();
  await expect(page.getByText("Employees in this run")).toBeVisible();
  await expect(chipFor(page, "No submitted salary assignment (no slip can be made)")).toHaveText("1");
  await expect(page.getByText(NO_ASSIGNMENT).first()).toBeVisible();
  await expect(chipFor(page, "Joined during the period")).toHaveText("1");
  await expect(chipFor(page, "Leaving during the period")).toHaveText("1");
  await expect(chipFor(page, "Leave applications still pending")).toHaveText("0");
  const report = await page.locator("body").innerText();
  expect(report).not.toMatch(/account number|ifsc|bank number/i);          // payment details are only counted
  expect(dbQuery<number>("slip_count")).toBe(0);                    // checking creates nothing
  expect(dbQuery<number>("entry_count")).toBe(0);
});

test("dates are validated on the screen and by the server", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await expect(page.getByRole("button", { name: "Create entry" })).toBeDisabled();            // empty dates
  await fillPeriod(page, "2026-04-30", "2026-04-01");                                          // end before start
  await page.getByRole("button", { name: "Create entry" }).click();
  await expect(alertOf(page)).toContainText("end date is before the start date");
  await fillPeriod(page, APRIL_START, APRIL_END);
  await page.getByLabel("Branch").fill("Nowhere");                                             // matches nobody
  await page.getByRole("button", { name: "Create entry" }).click();
  await expect(alertOf(page)).toContainText("No employees match");
  expect(dbQuery<number>("entry_count")).toBe(0);
});

test("create entry, run it, one employee fails, the rest get the right slips", async ({ as }) => {
  const page = await as("admin");
  await openEntryTab(page);
  await fillPeriod(page, APRIL_START, APRIL_END);
  await page.getByRole("button", { name: "Create entry" }).click();
  await expect(page.getByText("0 / 9 employees done")).toBeVisible();
  await page.getByRole("button", { name: "Create slips" }).click();
  await expect(page.getByText("9 / 9 employees done")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("8 slips created")).toBeVisible();
  await expect(page.getByText("1 failed", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: NO_ASSIGNMENT, exact: true })).toBeVisible();                 // the failed list shows the code and the reason
  const reason = await page.getByRole("row", { name: new RegExp(NO_ASSIGNMENT) }).innerText();
  expect(reason).not.toMatch(/\d+\.\d{2}/);                                                    // never an amount

  const entry = dbQuery<EntryRow>("entry", APRIL_START);
  expect([entry.status, entry.total, entry.created, entry.failed]).toEqual(["slips_created", 9, 8, 1]);
  for (const [code, scenario] of Object.entries(APRIL)) {
    const slip = dbQuery<SlipRow>("slip", code, APRIL_START);
    const want = scenario.expected;
    expect(slip.is_shadow, `${code} shadow`).toBe(true);
    expect(close(slip.payment_days, want.payment_days), `${code} (${scenario.what}) payment days ${slip.payment_days} vs ${want.payment_days}`).toBe(true);
    expect(close(slip.lines.BASIC, want.basic), `${code} BASIC ${slip.lines.BASIC} vs ${want.basic}`).toBe(true);
    expect(close(slip.lines.HRA, want.hra), `${code} HRA ${slip.lines.HRA} vs ${want.hra}`).toBe(true);
    expect(close(slip.lines.SPECIAL, want.special), `${code} SPECIAL ${slip.lines.SPECIAL} vs ${want.special}`).toBe(true);
    expect(close(slip.lines.PF, want.pf), `${code} PF ${slip.lines.PF} vs ${want.pf}`).toBe(true);
    expect(close(slip.gross, want.gross), `${code} gross ${slip.gross} vs ${want.gross}`).toBe(true);
    expect(close(slip.net, want.net), `${code} net ${slip.net} vs ${want.net}`).toBe(true);
  }
  expect(dbQuery<SlipRow | null>("slip", NO_ASSIGNMENT, APRIL_START)).toBeNull();
});

test("a second entry for the same period is refused; the preparer cannot submit", async ({ as }) => {
  const admin = await as("admin");
  await openEntryTab(admin);
  await fillPeriod(admin, APRIL_START, APRIL_END);
  await admin.getByRole("button", { name: "Create entry" }).click();
  await expect(alertOf(admin)).toContainText("already an active payroll entry");
  const entryId = dbQuery<EntryRow>("entry", APRIL_START).id;
  const response = await admin.request.post(`/api/payroll/setup/entries/${entryId}/submit/`, { data: { acknowledge_failed: true } });
  expect(response.status()).toBe(403);                                                         // payroll.edit alone is not payroll.approve
  expect(dbQuery<EntryRow>("entry", APRIL_START).status).toBe("slips_created");
});

test("the approver must tick the confirmation for the failed employee before submit", async ({ as }) => {
  const page = await as("approver");
  await openEntryTab(page);
  await openEntry(page, /Slips created/);
  const submit = page.getByRole("button", { name: "Submit entry" });
  await expect(page.getByText("1 employees failed and will not be paid in this run")).toBeVisible();
  await expect(submit).toBeDisabled();                                                         // not sent automatically
  await page.getByRole("checkbox").check();
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page.getByText("Submitted").first()).toBeVisible();
  const entry = dbQuery<EntryRow>("entry", APRIL_START);
  expect([entry.status, entry.submitted_by]).toEqual(["submitted", "e2e-approver@e2e.example.com"]);
  const audit = dbQuery<{ user: string; changes: { failed_count: number } }[]>("audit", "payroll_entry_failed_acknowledged");
  expect([audit[0].user, audit[0].changes.failed_count]).toEqual(["e2e-approver@e2e.example.com", 1]);
  expect(dbQuery<SlipRow>("slip", "E2E001", APRIL_START).status).toBe("submitted");
});

test("cancelling a submitted entry: payroll.edit alone is refused; a different approver can, with a reason", async ({ as }) => {
  const admin = await as("admin");                                                             // prepared the entry: refused (separation of duties)
  const otherEditor = await as("admin2");                                                      // has payroll.edit only: refused (permission)
  const entryId = dbQuery<EntryRow>("entry", APRIL_START).id;
  expect((await admin.request.post(`/api/payroll/setup/entries/${entryId}/cancel/`, { data: { reason: "x" } })).status()).toBe(400);
  expect((await otherEditor.request.post(`/api/payroll/setup/entries/${entryId}/cancel/`, { data: { reason: "x" } })).status()).toBe(403);
  expect(dbQuery<EntryRow>("entry", APRIL_START).status).toBe("submitted");
  const same = await as("approver");                                                           // the person who submitted is not the preparer: allowed
  await openEntryTab(same);
  await openEntry(same, /Submitted/);
  await same.getByRole("button", { name: "Cancel entry" }).click();
  await same.getByRole("button", { name: "Confirm cancel" }).click();                          // no reason typed
  await expect(alertOf(same)).toContainText("Give a reason for cancelling");
  expect(dbQuery<EntryRow>("entry", APRIL_START).status).toBe("submitted");
  await same.getByLabel("Reason for cancelling").fill("Posted with the wrong dates (test)");
  await same.getByRole("button", { name: "Confirm cancel" }).click();
  await expect(same.getByText("Cancelled", { exact: false }).first()).toBeVisible();
  const entry = dbQuery<EntryRow>("entry", APRIL_START);
  expect([entry.status, entry.cancel_reason]).toEqual(["cancelled", "Posted with the wrong dates (test)"]);
  expect(dbQuery<SlipRow | null>("slip", "E2E001", APRIL_START)).toBeNull();                  // its slips are cancelled, not deleted
});
