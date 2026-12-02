// Salary slips on the screen: calculate one, download the payslip PDF and read the figures in it, additional salary (add and replace), the
// slip life cycle, and a look at the Shadow comparison and CTC conversion tabs.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { alertOf, clearPayroll, dbQuery, expect, openSetup, pickEmployee, PROJECT_PYTHON, test, type SlipRow } from "./helpers";
import { APRIL, APRIL_START, close } from "./expected";

const modal = (page: Page) => page.locator("[role=dialog]");

function pdfText(file: string): string {
  return execFileSync(PROJECT_PYTHON, [path.resolve(__dirname, "pdf_text.py")], { input: readFileSync(file), encoding: "utf8" });
}

test.beforeAll(() => { clearPayroll(); });

test("calculate a slip for one employee on the screen and open it", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary slips");
  await pickEmployee(page, "E2E001");
  await page.getByLabel("Month").fill("2026-04");
  await page.getByRole("button", { name: "Calculate slip" }).click();
  await expect(modal(page).getByText("Shadow slip")).toBeVisible();
  const slip = dbQuery<SlipRow>("slip", "E2E001", APRIL_START);
  const want = APRIL.E2E001.expected;
  expect([slip.status, slip.is_shadow]).toEqual(["draft", true]);
  expect(close(slip.gross, want.gross) && close(slip.net, want.net) && close(slip.lines.PF, want.pf)).toBe(true);     // 30,000 gross, 1,800 PF, 28,200 net
  await expect(modal(page).getByText("Rupees Twenty Eight Thousand Two Hundred Only")).toBeVisible();
});

test("the payslip PDF carries the same figures", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary slips");
  await page.locator("tbody tr").filter({ hasText: "E2E001" }).first().click();
  const [download] = await Promise.all([page.waitForEvent("download"), modal(page).getByRole("button", { name: "PDF" }).click()]);
  const file = path.resolve(__dirname, ".results", "slip-E2E001.pdf");
  await download.saveAs(file);
  const text = pdfText(file).replace(/,/g, "");
  expect(text).toContain("E2E001");
  expect(text).toContain("SHADOW");
  for (const figure of ["30000", "1800", "28200", "15000", "6000", "9000"]) expect(text, `PDF should show ${figure}`).toContain(figure);
  expect(text).toMatch(/Twenty Eight Thousand Two Hundred/i);
});

test("a submitted slip cannot be recalculated; it can be cancelled", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary slips");
  await page.locator("tbody tr").filter({ hasText: "E2E001" }).first().click();
  await modal(page).getByRole("button", { name: "Submit", exact: true }).click();
  await expect.poll(() => dbQuery<SlipRow>("slip", "E2E001", APRIL_START).status).toBe("submitted");
  const recalculated = await page.request.post(`/api/payroll/setup/slips/${dbQuery<SlipRow>("slip", "E2E001", APRIL_START).id}/recalculate/`);
  expect(recalculated.status()).toBe(400);
  expect((await recalculated.json()).message).toContain("Only a draft slip can be recalculated.");
  await expect(modal(page).getByRole("button", { name: "Cancel slip" })).toBeVisible();
  await modal(page).getByRole("button", { name: "Cancel slip" }).click();
  await expect.poll(() => dbQuery<SlipRow | null>("slip", "E2E001", APRIL_START)).toBeNull();                         // a cancelled slip no longer counts
});

test("additional salary adds to a slip, and a 'replace' amount overwrites the calculated one", async ({ as }) => {
  const page = await as("admin");
  const employee = (await (await page.request.get("/api/payroll/setup/employee-options/?q=E2E008")).json()).data.results[0].uuid as string;
  const addition = async (component: string, amount: string, overwrite: boolean) => {
    const created = await page.request.post("/api/payroll/setup/additional-salary/", {
      data: { employee, component, amount, payroll_date: "2026-04-30", overwrite_existing: overwrite, reason: "e2e" } });
    expect(created.status(), await created.text()).toBe(201);
    const id = (await created.json()).data.id as string;
    expect((await page.request.post(`/api/payroll/setup/additional-salary/${id}/submit/`)).status()).toBe(200);
  };
  const slip = async () => {
    const response = await page.request.post("/api/payroll/setup/slips/", { data: { employee, period_start: "2026-04-01", period_end: "2026-04-30" } });
    expect(response.status(), await response.text()).toBe(201);
    return dbQuery<SlipRow>("slip", "E2E008", APRIL_START);
  };
  await addition("BONUS", "2500", false);
  let result = await slip();
  expect([Number(result.lines.BONUS), Number(result.gross)]).toEqual([2500, 32500]);                  // 30,000 + 2,500
  await addition("HRA", "1000", true);                                                                // replaces the 6,000 calculated HRA
  result = await slip();                                                                              // the same draft is recalculated
  expect([Number(result.lines.HRA), Number(result.gross)]).toEqual([1000, 27500]);                    // 15,000 + 1,000 + 9,000 + 2,500
  expect(dbQuery<number>("slip_count")).toBe(1);                                                      // one slip, not two
});

test("Shadow comparison and CTC conversion open; their action buttons wait for a choice", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Shadow comparison");
  await expect(page.getByText("Choose a live payroll cycle to compare.")).toBeVisible();
  await expect(page.getByRole("button", { name: "CSV" })).toBeDisabled();
  await openSetup(page, "CTC conversion");
  await expect(page.getByRole("button", { name: "Make draft assignments" })).toBeDisabled();
  await expect(alertOf(page)).toHaveCount(0);
});
