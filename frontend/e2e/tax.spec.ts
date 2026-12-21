// Phase 4 (income tax, shadow): slabs with rebate and surcharge, previous employer income, declaration windows and the regime lock, exemption
// proofs, the tax computation sheet on a slip, and the year adding up to the exact annual tax. Figures are worked out here by hand:
//  E2E010: new regime, 100,000 a month = 1,200,000 a year; standard deduction 75,000 -> taxable 1,125,000;
//          slab tax 20,000 (5% of 300k-700k) + 30,000 (10% of 700k-1M) + 18,750 (15% of 125k) = 68,750; cess 4% = 2,750; annual tax 71,500.
//  E2E011: old regime, declares 150,000 (cap 150,000): taxable 1,200,000 - 150,000 - 50,000 = 1,000,000; tax 12,500 + 100,000 = 112,500; cess 4,500 = 117,000.
//          After HR approves only 100,000: taxable 1,050,000; tax 12,500 + 100,000 + 15,000 = 127,500; cess 5,100 = 132,600.
import type { APIRequestContext, Page } from "@playwright/test";
import { fillDate, alertOf, dbQuery, expect, loadTax, loginNow, openSetup, pickEmployee, test, type SlipRow } from "./helpers";

test.beforeAll(() => { loadTax(); });

const halfUp = (value: number): number => Math.floor(value + 0.5);
const FY_MONTHS: [number, number][] = [[2026, 4], [2026, 5], [2026, 6], [2026, 7], [2026, 8], [2026, 9], [2026, 10], [2026, 11], [2026, 12], [2027, 1], [2027, 2], [2027, 3]];
const first = (year: number, month: number): string => `${year}-${String(month).padStart(2, "0")}-01`;
const last = (year: number, month: number): string => `${year}-${String(month).padStart(2, "0")}-${String(new Date(year, month, 0).getDate()).padStart(2, "0")}`;

function spread(annual: number, months: number): number[] {
  const parts: number[] = [];
  let deducted = 0;
  for (let left = months; left > 0; left -= 1) { const part = halfUp((annual - deducted) / left); parts.push(part); deducted += part; }
  return parts;
}

async function employeeId(request: APIRequestContext, code: string): Promise<string> {
  const body = await (await request.get(`/api/payroll/setup/employee-options/?q=${code}`)).json();
  return body.data.results[0].uuid as string;
}

async function makeSlip(request: APIRequestContext, uuid: string, year: number, month: number): Promise<{ id: string }> {
  const response = await request.post("/api/payroll/setup/slips/", { data: { employee: uuid, period_start: first(year, month), period_end: last(year, month) } });
  expect(response.status(), await response.text()).toBe(201);
  return (await response.json()).data as { id: string };
}

const tds = (code: string, year: number, month: number): number => Number(dbQuery<SlipRow>("slip", code, first(year, month)).lines.TDS);
const modal = (page: Page) => page.locator("[role=dialog]");

test("the slab editor shows the rebate and surcharge and saves a change", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Income tax slabs");
  await page.getByText("E2E new regime (fictional)").click();
  await expect(page.getByLabel("Rebate applies up to taxable income of")).toHaveValue("700000.00");
  await expect(page.getByLabel("Largest rebate (blank = all the tax)")).toHaveValue("20000.00");
  await expect(page.getByLabel("Surcharge from income")).toHaveValue("5000000");
  await expect(page.getByLabel("Surcharge percent")).toHaveValue("10");
  await expect(page.getByText("Verify every rate and limit with a chartered accountant before use.")).toBeVisible();
  await page.getByLabel("Largest rebate (blank = all the tax)").fill("");                       // blank = the whole tax
  await page.getByRole("button", { name: "+ Add surcharge band" }).click();
  await page.getByLabel("Surcharge from income").nth(1).fill("10000000");
  await page.getByLabel("Surcharge percent").nth(1).fill("15");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(modal(page)).toBeHidden();
  const stored = dbQuery<{ rebate_max: string | null; surcharge: { from: string; rate: string }[] }[]>("slab_full", "E2E new regime (fictional)")[0];
  expect(stored.rebate_max).toBeNull();
  expect(stored.surcharge.map(band => [Number(band.from), Number(band.rate)])).toEqual([[5000000, 0.1], [10000000, 0.15]]);
});

test("invalid surcharge and rebate values are refused with a message", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Income tax slabs");
  await page.getByText("E2E new regime (fictional)").click();
  await page.getByLabel("Surcharge percent").first().fill("250");                               // above 100
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toBeVisible();
  await page.getByLabel("Surcharge percent").first().fill("10");
  await page.getByLabel("Surcharge from income").nth(1).fill("5000000");                         // same start as band one
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toContainText("Two surcharge bands start at the same income.");
  await page.getByLabel("Surcharge from income").nth(1).fill("10000000");
  await page.getByLabel("Largest rebate (blank = all the tax)").fill("-5");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toContainText(/greater than or equal to 0/);
});

test("previous employer income: validation, save and the stored values", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Tax inputs");
  await page.getByRole("button", { name: "Save previous employer income" }).waitFor();
  await expect(page.getByRole("button", { name: "Save previous employer income" })).toBeDisabled();            // nothing chosen yet
  await pickEmployee(page, "E2E012");
  await page.getByLabel("Previous employer income").fill("-1");
  await page.getByRole("button", { name: "Save previous employer income" }).click();
  await expect(alertOf(page)).toContainText(/greater than or equal to 0/);
  await page.getByLabel("Previous employer income").fill("1000");
  await page.getByLabel("Previous employer tax deducted").fill("2000");
  await page.getByRole("button", { name: "Save previous employer income" }).click();
  await expect(alertOf(page)).toContainText("The tax deducted cannot be more than the income.");
  expect(dbQuery<unknown[]>("previous_income", "E2E012")).toHaveLength(0);
  await page.getByLabel("Previous employer income").fill("600000");
  await page.getByLabel("Previous employer tax deducted").fill("20000");
  await page.getByLabel("Note").fill("Fictional earlier job");
  await page.getByRole("button", { name: "Save previous employer income" }).click();
  await expect(page.getByRole("cell", { name: "600000.00" })).toBeVisible();
  expect(dbQuery<{ fy: number; income: string; tax: string }[]>("previous_income", "E2E012")).toEqual([{ fy: 2026, income: "600000.00", tax: "20000.00" }]);
});

test("declaration window: a closing date before the opening date is refused; the regime lock date saves", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Tax inputs");
  await page.getByRole("button", { name: "Declaration windows", exact: true }).click();
  const fill = async (label: string, value: string) => fillDate(page.getByLabel(label, { exact: true }), value);
  await fill("Declarations open from", "2026-04-01"); await fill("Declarations open to", "2026-06-30");
  await fill("Proofs open from", "2027-01-31"); await fill("Proof cut-off", "2026-12-01");
  await page.getByRole("button", { name: "Save window" }).click();
  await expect(alertOf(page)).toContainText("The closing date is before the opening date.");
  await fill("Proofs open from", "2026-12-01"); await fill("Proof cut-off", "2027-01-31"); await fill("Regime locked after", "2026-07-31");
  await page.getByRole("button", { name: "Save window" }).click();
  await expect.poll(() => dbQuery<{ lock: string }[]>("window")[0]?.lock).toBe("2026-07-31");
});

test("an employee cannot change their regime after the lock date", async ({ browser }) => {
  const page = await loginNow(browser, "taxemp");
  expect((await page.request.get("/api/payroll/tax-declarations/me/")).status()).toBe(200);
  const response = await page.request.patch("/api/payroll/tax-declarations/me/", { data: { tax_regime: "old" } });
  expect(response.status()).toBe(409);
  expect((await response.json()).message).toContain("was locked on 2026-07-31");
  await page.context().close();
});

test("the year of slips: each month's tax, and the total is exactly the annual tax", async ({ as }) => {
  const admin = await as("admin");
  const jaya = await employeeId(admin.request, "E2E010");
  for (const [year, month] of FY_MONTHS) await makeSlip(admin.request, jaya, year, month);
  const expected = spread(71500, 12);
  const actual = FY_MONTHS.map(([year, month]) => tds("E2E010", year, month));
  expect(actual).toEqual(expected);
  expect(actual[0]).toBe(5958);                                                                 // 71,500 / 12 = 5,958.33
  expect(actual.reduce((sum, value) => sum + value, 0)).toBe(71500);                            // the last month takes the exact remainder
});

test("the slip shows the tax computation sheet", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary slips");
  await page.locator("tbody tr").filter({ hasText: "E2E010" }).filter({ hasText: "01-04-2026" }).first().click();
  await expect(modal(page).getByText("INCOME TAX COMPUTATION")).toBeVisible();
  const row = (label: string) => modal(page).getByRole("row", { name: new RegExp(`^${label}`) });
  await expect(row("Projected income for the year")).toContainText("1200000.00");
  await expect(row("Standard deduction")).toContainText("75000.00");
  await expect(row("Taxable income")).toContainText("1125000.00");
  await expect(row("Tax on the slabs")).toContainText("68750.00");
  await expect(row("Health and education cess")).toContainText("2750.00");
  await expect(row("Tax for the year")).toContainText("71500.00");
  await expect(row("Tax already deducted")).toContainText("0.00");
  await expect(row("Tax for this month")).toContainText("5958.00");
});

test("a mid-year joiner's previous employer income and tax are in the projection", async ({ as }) => {
  const admin = await as("admin");
  const lata = await employeeId(admin.request, "E2E012");
  await makeSlip(admin.request, lata, 2026, 10);
  const slip = dbQuery<SlipRow>("slip", "E2E012", first(2026, 10));
  expect(Number(slip.lines.TDS)).toBe(8583);                                                     // (71,500 - 20,000) / 6 months = 8,583.33
  const sheet = await (await admin.request.get(`/api/payroll/tax-sheets/${slip.id}/`)).json();
  expect([sheet.data.sheet.projected_income, sheet.data.sheet.tax_already_deducted, sheet.data.sheet.remaining_months]).toEqual(["1200000.00", "20000.00", 6]);
});

test("exemption proofs: HR must give a reason to reject, cannot approve more than declared, and can approve less", async ({ as }) => {
  const admin = await as("admin");
  const kiran = await employeeId(admin.request, "E2E011");
  for (const [year, month] of FY_MONTHS.slice(0, 10)) await makeSlip(admin.request, kiran, year, month);            // April to January: declared basis
  expect(FY_MONTHS.slice(0, 10).map(([year, month]) => tds("E2E011", year, month))).toEqual(Array(10).fill(9750));   // 117,000 / 12 each month

  const page = await as("taxhr");
  await openSetup(page, "Tax inputs");
  await page.getByRole("button", { name: "Exemption proofs", exact: true }).click();
  await expect(page.getByRole("row", { name: /E2E011/ })).toContainText("150000.00");
  await page.getByRole("button", { name: "Reject" }).click();
  await expect(alertOf(page)).toContainText("Give a reason for rejecting the proof.");
  await page.getByLabel("Approved amount").fill("150001");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(alertOf(page)).toContainText("The approved amount must be between 0 and the declared amount.");
  expect(dbQuery<{ status: string }[]>("proof", "E2E011")[0].status).toBe("pending");
  await page.getByLabel("Approved amount").fill("100000");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect.poll(() => dbQuery<{ status: string; approved: string }[]>("proof", "E2E011")[0]).toMatchObject({ status: "approved", approved: "100000.00" });
});

test("after the proof cut-off only the approved amount counts: tax rises in the remaining months and the year adds up", async ({ as }) => {
  const admin = await as("admin");
  const kiran = await employeeId(admin.request, "E2E011");
  const february = await makeSlip(admin.request, kiran, 2027, 2);
  const sheet = (await (await admin.request.get(`/api/payroll/tax-sheets/${february.id}/`)).json()).data.sheet;
  expect([sheet.exemption_basis, sheet.exemptions_total, sheet.annual_tax]).toEqual(["approved_proofs", "100000.00", "132600.00"]);
  expect(tds("E2E011", 2027, 2)).toBe(17550);                                                    // (132,600 - 97,500 already) / 2 months left
  await makeSlip(admin.request, kiran, 2027, 3);
  expect(tds("E2E011", 2027, 3)).toBe(17550);
  const total = FY_MONTHS.reduce((sum, [year, month]) => sum + tds("E2E011", year, month), 0);
  expect(total).toBe(132600);
  expect(tds("E2E011", 2027, 2)).toBeGreaterThan(tds("E2E011", 2027, 1));
});

test("who can see or change tax data is enforced by the server", async ({ as, browser }) => {
  const slip = dbQuery<SlipRow>("slip", "E2E010", first(2026, 4));
  const sheetUrl = `/api/payroll/tax-sheets/${slip.id}/`;
  const status = async (who: Parameters<typeof as>[0], method: "get" | "post", url: string, data?: object) =>
    (await (await as(who)).request[method](url, data ? { data } : undefined)).status();
  expect(await status("admin", "get", sheetUrl)).toBe(200);
  expect(await status("hr", "get", sheetUrl)).toBe(200);                                         // payroll.view
  expect(await status("employee", "get", sheetUrl)).toBe(403);                                   // another employee's slip
  expect(await status("nopayroll", "get", sheetUrl)).toBe(403);
  const owner = await loginNow(browser, "taxemp");
  expect((await owner.request.get(sheetUrl)).status()).toBe(200);                                // the employee themselves
  await owner.context().close();
  const previous = { employee: "00000000-0000-0000-0000-000000000000", financial_year_start: 2026, income: "1", tax_deducted: "0" };
  expect(await status("hr", "post", "/api/payroll/setup/previous-employer-income/", previous)).toBe(403);          // view only
  expect(await status("nopayroll", "get", "/api/payroll/setup/previous-employer-income/")).toBe(403);
  expect(await status("admin", "get", "/api/payroll/setup/tax-proofs/")).toBe(403);                                // payroll.edit is not the review permission
  expect(await status("hr", "post", "/api/payroll/setup/tax-windows/", { financial_year_start: 2030 })).toBe(403);
  expect(await status("taxhr", "get", "/api/payroll/setup/tax-proofs/")).toBe(200);
});
