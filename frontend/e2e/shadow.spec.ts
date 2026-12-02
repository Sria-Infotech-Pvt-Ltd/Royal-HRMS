// Shadow comparison and CTC conversion with seeded live payroll data (fictional): a live April 2026 cycle with three payslips and two people who
// only have a CTC record. Live data is only read. Income tax differences must sit in their own section, "Expected: live uses a flat estimate".
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { alertOf, clearPayroll, dbQuery, expect, loadLive, openSetup, test } from "./helpers";

test.describe.configure({ mode: "serial" });
test.beforeAll(() => { loadLive(); clearPayroll(); });

const section = (page: Page) => page.getByRole("region", { name: "Income tax (TDS)" });
const mainTable = (page: Page) => page.locator("table").first();

test("a payroll user not assigned to a branch is told why the list of live cycles is empty", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Shadow comparison");
  await expect(page.getByText("Your account is not assigned to a branch. Contact an administrator.")).toBeVisible();
});

test("nothing to compare until the new engine has run for the cycle", async ({ as }) => {
  const page = await as("super");
  await openSetup(page, "Shadow comparison");
  await page.getByLabel("Live payroll cycle").selectOption({ label: "2026-04-01 → 2026-04-30" });
  await expect(page.getByText("No differences above the tolerance.")).toBeVisible();
  await expect(page.getByRole("button", { name: "CSV" })).toBeEnabled();
  expect(dbQuery<number>("slip_count")).toBe(0);
});

test("running the new engine makes shadow slips and lists pay differences apart from tax", async ({ as }) => {
  const page = await as("super");
  await openSetup(page, "Shadow comparison");
  await page.getByLabel("Live payroll cycle").selectOption({ label: "2026-04-01 → 2026-04-30" });
  await page.getByRole("button", { name: "Run the new engine for this cycle" }).click();
  await expect.poll(() => dbQuery<number>("slip_count")).toBe(3);                                // E2E001, E2E004, E2E010: one shadow slip each
  const main = mainTable(page);
  await expect(main.getByRole("row", { name: /E2E004/ }).filter({ hasText: "PF" })).toContainText("-138");              // 1,662 in the new engine against 1,800 live
  await expect(main.getByRole("row", { name: /E2E004/ }).filter({ hasText: "TOTAL DEDUCTIONS" })).toContainText("-138");
  await expect(main.getByRole("row", { name: /E2E004/ }).filter({ hasText: "NET PAY" })).toContainText("138");
  await expect(main.getByRole("row", { name: /E2E001/ })).toHaveCount(0);                        // it agrees, so it is not in the differences
  await expect(main.getByRole("row", { name: /E2E010/ })).toHaveCount(0);                        // its totals differ only because of tax
  await expect(page.getByText("1 differences above ₹1", { exact: false }).or(page.getByText(/differences above ₹/))).toBeVisible();
});

test("income tax differences are in their own labelled section", async ({ as }) => {
  const page = await as("super");
  await openSetup(page, "Shadow comparison");
  await page.getByLabel("Live payroll cycle").selectOption({ label: "2026-04-01 → 2026-04-30" });
  await expect(section(page)).toBeVisible();
  await expect(section(page).getByText("Expected: live uses a flat estimate")).toBeVisible();
  await expect(section(page).getByText("1 tax differences above the tolerance")).toBeVisible();
  const row = section(page).getByRole("row", { name: /E2E010/ });
  await expect(row).toContainText("TDS");
  await expect(row).toContainText("5000");
  await expect(row).toContainText("5958");
  await expect(row).toContainText("958");
});

test("'Only differences' off shows the lines that agree; the CSV carries the section", async ({ as }) => {
  const page = await as("super");
  await openSetup(page, "Shadow comparison");
  await page.getByLabel("Live payroll cycle").selectOption({ label: "2026-04-01 → 2026-04-30" });
  await page.getByLabel("Only differences").uncheck();
  await expect(mainTable(page).getByRole("row", { name: /E2E001/ }).filter({ hasText: "NET PAY" })).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "CSV" }).click()]);
  const file = path.resolve(__dirname, ".results", "shadow.csv");
  await download.saveAs(file);
  const text = readFileSync(file, "utf8");
  expect(text.split(/\r?\n/)[0]).toBe("employee_code,component,live,new,difference,flagged,section");
  expect(text).toMatch(/E2E010,TDS,5000.*,5958.*,958.*,YES,income tax \(expected: live uses a flat estimate\)/);
  expect(text).toMatch(/E2E004,PF,1800.*,1662.*,-138.*,YES,pay/);
});

test("the live payroll data was only read", async () => {
  expect(dbQuery<{ income_tax: string; pf: string; net: string }>("live_payslip", "E2E010")).toEqual({ income_tax: "5000.00", pf: "0.00", net: "95000.00" });
  expect(dbQuery<{ pf: string }>("live_payslip", "E2E004").pf).toBe("1800.00");
});

test("a viewer has no button to run the engine, and the server refuses them", async ({ as }) => {
  const page = await as("hr");
  await openSetup(page, "Shadow comparison");
  await expect(page.getByRole("button", { name: "Run the new engine for this cycle" })).toHaveCount(0);
  expect((await (await as("hr")).request.post("/api/payroll/setup/shadow/run/", { data: {} })).status()).toBe(403);
});

test.describe("CTC conversion", () => {
  test("the action waits for a structure; converting makes drafts for people with only a CTC record", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "CTC conversion");
    await expect(page.getByRole("button", { name: "Make draft assignments" })).toBeDisabled();
    await page.getByLabel("Salary structure").selectOption({ label: "E2E-STD · E2E standard" });
    await page.getByRole("button", { name: "Make draft assignments" }).click();
    for (const code of ["E2E020", "E2E021"]) {
      const row = page.getByRole("row", { name: new RegExp(code) });
      await expect(row).toContainText("480000");                                                 // annual CTC
      await expect(row).toContainText("40000");                                                  // base = 480,000 / 12
      const stored = dbQuery<{ base: string; status: string }[]>("assignments", code);
      expect(stored).toEqual([expect.objectContaining({ base: "40000.00", status: "draft" })]);   // a draft, never submitted
    }
    await page.getByRole("row", { name: /E2E020/ }).click();                                     // a row opens to show live against new per component
    await expect(page.getByText(/BASIC: .* → /)).toBeVisible();
    expect(dbQuery<number>("slip_count")).toBe(3);                                               // conversion makes no slips
  });

  test("a second conversion skips people already converted", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "CTC conversion");
    await page.getByLabel("Salary structure").selectOption({ label: "E2E-STD · E2E standard" });
    await page.getByRole("button", { name: "Make draft assignments" }).click();
    await expect(page.getByText(/Skipped:.*E2E020/)).toBeVisible();
    expect(dbQuery<unknown[]>("assignments", "E2E020")).toHaveLength(1);                          // not converted twice
  });

  test("a viewer has no conversion button; the server refuses them too", async ({ as }) => {
    const page = await as("hr");
    await openSetup(page, "CTC conversion");
    await expect(page.getByRole("button", { name: "Make draft assignments" })).toHaveCount(0);
    expect((await (await as("hr")).request.post("/api/payroll/setup/ctc-conversion/", { data: {} })).status()).toBe(403);
  });
});
