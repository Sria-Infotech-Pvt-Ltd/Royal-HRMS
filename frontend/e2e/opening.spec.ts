// Opening balances (go-live in the middle of a year) and the tax regime lock override, through the screens.
// Hand-worked go-live case: E2E010 earns 100,000 a month (new regime, annual tax 71,500 on 1,200,000). Opening: April-November taxable 800,000, tax 47,001.
// December: 24,499 left over 4 months = 6,125; then 18,374 / 3 = 6,125; then 12,249 / 2 = 6,124.5 -> 6,125; and the last month takes the remainder 6,124.
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { alertOf, clearPayroll, dbQuery, expect, loadLive, loginNow, openSetup, pickEmployee, test, type SlipRow } from "./helpers";

test.describe.configure({ mode: "serial" });
const HEADER = "employee_code,taxable_earnings,tds_deducted,exemptions,previous_employer_income,previous_employer_tax\n";
const FILES = path.resolve(__dirname, ".results", "files");
const FY = "2026";

function csvFile(name: string, body: string): string {
  mkdirSync(FILES, { recursive: true });
  const file = path.join(FILES, name);
  writeFileSync(file, HEADER + body);
  return file;
}

interface Batch { id: string; status: string; rows: number; source: string; errors: number; warnings: number; prepared_by: string; approved_by: string }
const batches = (): Batch[] => dbQuery<Batch[]>("opening", FY);
const modal = (page: Page) => page.locator("[role=dialog]");

async function upload(page: Page, file: string, month = "2026-12"): Promise<void> {
  await page.getByLabel("First month calculated by the new engine").fill(month);
  await page.getByLabel("Opening balances CSV file").setInputFiles(file);
  await page.getByRole("button", { name: "Import CSV" }).click();
}

async function openBatch(page: Page, index: number): Promise<void> {
  await expect(async () => {
    await page.locator("table").first().locator("tbody tr").nth(index).click();
    await expect(page.getByText("Prepared by")).toBeVisible({ timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
}

test.beforeAll(() => { loadLive(); clearPayroll(); });
test.afterAll(async ({ browser }) => {                                                          // leave no approved balances behind for the tax tests
  const approver = await loginNow(browser, "approver");                                         // an approved batch needs payroll.approve (and not its preparer)
  const editor = await loginNow(browser, "both");                                               // a draft needs payroll.edit
  for (const batch of batches().filter(item => item.status !== "cancelled")) {
    const who = batch.status === "approved" ? approver : editor;
    await who.request.post(`/api/payroll/setup/opening-balances/${batch.id}/cancel/`, { data: { reason: "clean up after the test" } });
  }
  await approver.context().close();
  await editor.context().close();
  clearPayroll();
});

test("the import needs a month; a file with problems is stored with its report and cannot be approved", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Opening balances");
  await expect(page.getByRole("button", { name: "Import CSV" })).toBeDisabled();                  // no month chosen yet
  const bad = csvFile("bad.csv", "NOBODY,1000,0,0,0,0\nE2E010,-5,0,0,0,0\nE2E010,900,9999,0,0,0\n");
  await upload(page, bad);
  await expect(page.locator("table").first().locator("tbody tr")).toHaveCount(1);
  await openBatch(page, 0);
  const box = alertOf(page);
  await expect(box).toContainText("Problems to fix (approval is blocked)");
  await expect(box).toContainText("NOBODY: No employee has this code.");
  await expect(box).toContainText("E2E010: Taxable earnings cannot be negative.");
  await expect(box).toContainText("E2E010: The employee appears more than once.");
  expect(await box.innerText()).not.toMatch(/1000|9999/);                                        // the report names codes and problems, never amounts
  expect(batches()[0]).toMatchObject({ status: "draft", errors: 3 });
});

test("an approver cannot approve while problems remain; cancelling needs a reason", async ({ as }) => {
  const approver = await as("approver");
  await openSetup(approver, "Opening balances");
  await openBatch(approver, 0);
  await approver.getByRole("button", { name: "Approve opening balances" }).click();
  await expect(approver.getByText("problem(s) in the validation report must be fixed first")).toBeVisible();
  expect(batches()[0].status).toBe("draft");
  const admin = await as("admin");
  await openSetup(admin, "Opening balances");
  await openBatch(admin, 0);
  await admin.getByRole("button", { name: "Cancel batch" }).click();
  await admin.getByRole("button", { name: "Confirm cancel" }).click();                           // no reason typed
  await expect(admin.getByText("Give a reason for cancelling.")).toBeVisible();
  await admin.getByLabel("Reason for cancelling").fill("Wrong file");
  await admin.getByRole("button", { name: "Confirm cancel" }).click();
  await expect.poll(() => batches()[0].status).toBe("cancelled");
});

test("a bad file type and a missing file are refused", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Opening balances");
  await page.getByLabel("First month calculated by the new engine").fill("2026-12");
  await page.getByRole("button", { name: "Import CSV" }).click();                                 // no file
  await expect(alertOf(page)).toContainText("Choose a CSV file.");
  mkdirSync(FILES, { recursive: true });
  const text = path.join(FILES, "balances.txt");
  writeFileSync(text, "x");
  await page.getByLabel("Opening balances CSV file").setInputFiles(text);
  await page.getByRole("button", { name: "Import CSV" }).click();
  await expect(alertOf(page)).toContainText("The file must be a .csv of at most 5 MB.");
  await page.getByLabel("First month calculated by the new engine").fill("2026-04");           // the first month of the year: nothing to carry in
  await page.getByLabel("Opening balances CSV file").setInputFiles(csvFile("ok.csv", "E2E010,800000,47001,0,0,0\n"));
  await page.getByRole("button", { name: "Import CSV" }).click();
  await expect(alertOf(page)).toContainText("The cut-over month must be after the start of FY 2026-27 and inside it.");
});

test("a clean file: the preparer cannot approve it, a different approver can, and then it is used", async ({ as }) => {
  const both = await as("both");
  await openSetup(both, "Opening balances");
  await upload(both, csvFile("good.csv", "E2E010,800000,47001,0,0,0\n"));
  await expect.poll(() => batches().filter(item => item.status === "draft").length).toBe(1);
  const draft = batches().find(item => item.status === "draft")!;
  expect([draft.errors, draft.prepared_by]).toEqual([0, "e2e-both@e2e.example.com"]);
  expect(draft.warnings).toBeGreaterThan(0);                                                     // active employees with no row are listed, not guessed
  await openBatch(both, 0);
  await expect(both.getByText("Warnings")).toBeVisible();
  await both.getByRole("button", { name: "Approve opening balances" }).click();                  // has payroll.approve, but prepared it
  await expect(alertOf(both)).toContainText("You prepared these opening balances, so someone else must approve them.");
  expect(batches().find(item => item.id === draft.id)!.status).toBe("draft");
  expect((await both.request.post(`/api/payroll/setup/opening-balances/${draft.id}/approve/`)).status()).toBe(400);   // refused by the server too
  const approver = await as("approver");
  await openSetup(approver, "Opening balances");
  await openBatch(approver, 0);
  await approver.getByRole("button", { name: "Approve opening balances" }).click();
  await expect.poll(() => batches().find(item => item.id === draft.id)!.status).toBe("approved");
  expect(batches().find(item => item.id === draft.id)!.approved_by).toBe("e2e-approver@e2e.example.com");
  await expect(approver.getByRole("row", { name: /E2E010/ })).toContainText("800000.00");
});

test("go-live in December: April-November from the balances, and the year adds up to the exact annual tax", async ({ as }) => {
  const admin = await as("admin");
  const jaya = (await (await admin.request.get("/api/payroll/setup/employee-options/?q=E2E010")).json()).data.results[0].uuid as string;
  const month = async (year: number, number: number) => {
    const last = new Date(year, number, 0).getDate();
    const response = await admin.request.post("/api/payroll/setup/slips/", { data: { employee: jaya, period_start: `${year}-${String(number).padStart(2, "0")}-01`, period_end: `${year}-${String(number).padStart(2, "0")}-${last}` } });
    expect(response.status(), await response.text()).toBe(201);
    return dbQuery<SlipRow>("slip", "E2E010", `${year}-${String(number).padStart(2, "0")}-01`);
  };
  const december = await month(2026, 12);
  const sheet = (await (await admin.request.get(`/api/payroll/tax-sheets/${december.id}/`)).json()).data.sheet;
  expect([sheet.opening_balance_used, sheet.earned_so_far, sheet.projected_income, sheet.annual_tax, sheet.tax_already_deducted, sheet.remaining_months])
    .toEqual([true, "800000.00", "1200000.00", "71500.00", "47001.00", 4]);
  const slips = [december, await month(2027, 1), await month(2027, 2), await month(2027, 3)];
  const tax = slips.map(slip => Number(slip.lines.TDS));
  expect(tax).toEqual([6125, 6125, 6125, 6124]);
  expect(47001 + tax.reduce((sum, value) => sum + value, 0)).toBe(71500);                        // exactly the annual tax
});

test("pull from live payroll: balances are added up from the live payslips and live data is not changed", async ({ as }) => {
  const approver = await as("approver");
  const before = dbQuery<{ income_tax: string }>("live_payslip", "E2E010");
  const admin = await as("admin");
  await openSetup(admin, "Opening balances");
  await admin.getByLabel("First month calculated by the new engine").fill("2026-05");
  await admin.getByRole("button", { name: "Pull from live payroll" }).click();                    // April is the only live cycle before May
  await expect.poll(() => batches().filter(item => item.source === "live").length).toBe(1);
  const live = batches().find(item => item.source === "live")!;
  const rows = dbQuery<Record<string, { taxable: string; tds: string }>>("opening_rows", live.id);
  expect(rows.E2E001).toEqual({ taxable: "30000.00", tds: "0.00" });
  expect(rows.E2E004).toEqual({ taxable: "27692.30", tds: "0.00" });
  expect(rows.E2E010).toEqual({ taxable: "100000.00", tds: "5000.00" });
  expect(dbQuery<{ income_tax: string }>("live_payslip", "E2E010")).toEqual(before);
  void approver;
});

test("regime lock: the employee is refused after the lock date; an approver overrides it with a reason that is audited", async ({ as, browser }) => {
  const admin = await as("admin");
  const window = await admin.request.post("/api/payroll/setup/tax-windows/", { data: { financial_year_start: 2026, declaration_open_from: "2026-04-01", declaration_open_to: "2026-06-30",
    proof_open_from: "2026-12-01", proof_open_to: "2027-01-31", regime_lock_date: "2026-07-31" } });
  expect(window.status()).toBeLessThan(300);
  const owner = await loginNow(browser, "taxemp");
  expect((await owner.request.patch("/api/payroll/tax-declarations/me/", { data: { tax_regime: "old" } })).status()).toBe(409);
  await owner.context().close();
  expect(dbQuery<string | null>("regime", "E2E010", FY)).not.toBe("old");

  const approver = await as("approver");
  await openSetup(approver, "Tax inputs");
  await approver.getByRole("button", { name: "Regime override", exact: true }).click();
  await pickEmployee(approver, "E2E011");
  await approver.getByLabel("Regime", { exact: true }).selectOption("new");
  await approver.getByRole("button", { name: "Override regime" }).click();                        // no reason
  await expect(alertOf(approver)).toContainText("Give a reason (at least 5 characters) for overriding the regime lock.");
  await approver.getByLabel("Reason for the override").fill("hr ok");
  await approver.getByRole("button", { name: "Override regime" }).click();
  await expect(approver.getByRole("status")).toContainText("E2E011");
  expect(dbQuery<string>("regime", "E2E011", FY)).toBe("new");
  const log = dbQuery<{ user: string; changes: { reason: string; from: string; to: string; locked: boolean } }[]>("audit", "tax_regime_override").at(-1)!;
  expect([log.user, log.changes.reason, log.changes.from, log.changes.to, log.changes.locked]).toEqual(["e2e-approver@e2e.example.com", "hr ok", "old", "new", true]);

  await approver.getByLabel("Regime", { exact: true }).selectOption("old");                      // put it back, with a reason
  await approver.getByLabel("Reason for the override").fill("Employee asked to go back");
  await approver.getByRole("button", { name: "Override regime" }).click();
  await expect.poll(() => dbQuery<string>("regime", "E2E011", FY)).toBe("old");
});

test("only payroll.approve may override: a viewer sees why not, and the server refuses editors and employees", async ({ as }) => {
  const hr = await as("hr");
  await openSetup(hr, "Tax inputs");
  await hr.getByRole("button", { name: "Regime override", exact: true }).click();
  await expect(hr.getByText("Changing a locked tax regime needs the payroll approve permission.")).toBeVisible();
  const body = { employee: "00000000-0000-0000-0000-000000000000", financial_year_start: 2026, tax_regime: "old", reason: "A valid reason" };
  for (const who of ["admin", "hr", "employee", "nopayroll"] as const) {
    expect((await (await as(who)).request.post("/api/payroll/setup/tax-regime-override/", { data: body })).status(), who).toBe(403);
  }
});
