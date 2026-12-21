// Payroll reports (shadow slips): every report on the screen with its filters and exports, readable only with payroll.view. Three people in
// department E2E-ACCT, April 2026: E2E001 (net 28,200.00), E2E004 (net 26,030.30) and E2E008 (net 28,200.00), total net 82,430.30, gross 87,692.30.
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { fillDate, dbQuery, expect, openSetup, test } from "./helpers";
import { submittedEntry } from "./entrySetup";

test.describe.configure({ mode: "serial" });
test.beforeAll(async ({ browser }) => { await submittedEntry(browser); });

async function openReport(page: Page, name: string): Promise<void> {
  await openSetup(page, "Reports");
  await page.getByRole("button", { name, exact: true }).click();
}
const table = (page: Page, title: string) => page.locator(`table[aria-label="${title}"]`);

test("Payroll Register: employee by component, with totals", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Payroll Register");
  const register = table(page, "Payroll Register");
  await expect(register.locator("th", { hasText: "BASIC (earning)" })).toBeVisible();
  await expect(register.getByRole("row", { name: /E2E004/ })).toContainText("13846.15");
  await expect(register.getByRole("row", { name: /E2E004/ })).toContainText("26030.30");
  const totals = register.getByRole("row", { name: /^Totals/ });
  await expect(totals).toContainText("87692.30");                                               // gross
  await expect(totals).toContainText("5262.00");                                                // deductions
  await expect(totals).toContainText("82430.30");                                               // net
});

test("Salary Component Summary", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Salary Component Summary");
  const summary = table(page, "Salary Component Summary");
  await expect(summary.getByRole("row", { name: /BASIC/ })).toContainText("43846.15");
  await expect(summary.getByRole("row", { name: /PF/ })).toContainText("5262.00");
  await expect(summary.getByRole("row", { name: /^Totals/ })).toContainText("82430.30");                 // earnings 87,692.30 less deductions 5,262.00
});

test("Bank Remittance shows masked accounts and who is left out and why", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Bank Remittance");
  const remittance = table(page, "Bank Remittance");
  await expect(remittance.getByRole("row", { name: /E2E001/ })).toContainText("********3333");
  await expect(remittance.getByRole("row", { name: /E2E008/ })).toContainText("no bank details");
  await expect(remittance.getByRole("row", { name: /^Totals/ })).toContainText("54230.30");
  const text = await page.locator("body").innerText();
  for (const number of ["111122223333", "444455556666"]) expect(text).not.toContain(number);
});

test("Tax Deduction Summary has a column for the month", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Tax Deduction Summary");
  await expect(table(page, "Tax Deduction Summary").locator("th", { hasText: "2026-04" })).toBeVisible();
});

test("Attendance vs Payment Days agrees for slips made from the leave records", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Attendance vs Payment Days");
  const rows = table(page, "Attendance vs Payment Days");
  await expect(rows.getByRole("row", { name: /E2E004/ })).toContainText("24");                  // payment days: 26 - 2
  await expect(rows.getByRole("row", { name: /E2E004/ })).toContainText("agrees");
});

test("filters: branch, department and designation narrow the report; an impossible filter shows nothing", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Payroll Register");
  await page.getByLabel("Department").fill("E2E-ACCT");
  await expect(table(page, "Payroll Register").locator("tbody tr")).toHaveCount(4);            // three people and the totals row
  await page.getByLabel("Branch").fill("Nowhere");
  await expect(page.getByText("No slips match these filters.")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await fillDate(page.getByLabel("Period from"), "2026-05-01");
  await expect(page.getByText("No slips match these filters.")).toBeVisible();
  await fillDate(page.getByLabel("Period from"), "2026-04-01");
  await fillDate(page.getByLabel("Period to"), "2026-04-30");
  await page.getByLabel("Department").fill("E2E-ACCT");
  await page.getByLabel("Designation").fill("Nobody");
  await expect(page.getByText("No slips match these filters.")).toBeVisible();
});

test("CSV and Excel exports download the filtered table and are audit-logged", async ({ as }) => {
  const page = await as("hr");
  await openReport(page, "Payroll Register");
  await page.getByLabel("Department").fill("E2E-ACCT");
  const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
  const csvFile = path.resolve(__dirname, ".results", "register.csv");
  await csv.saveAs(csvFile);
  const lines = readFileSync(csvFile, "utf8").replace(/^﻿/, "").split(/\r?\n/).filter(Boolean);
  expect(lines[0]).toContain("Employee,Name,Period");
  expect(lines).toHaveLength(1 + 3 + 1);                                                        // header, three people, totals
  const [xlsx] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel" }).click()]);
  expect(xlsx.suggestedFilename()).toMatch(/^register-.*\.xlsx$/);
  const logged = dbQuery<{ changes: { report: string; format: string; rows: number } }[]>("audit", "payroll_report_exported");
  expect(logged.map(row => `${row.changes.report}:${row.changes.format}:${row.changes.rows}`)).toEqual(["register:csv:3", "register:xlsx:3"]);
});

test("only payroll.view reads the reports", async ({ as }) => {
  for (const [who, status] of [["hr", 200], ["admin", 200], ["approver", 200], ["approveronly", 403], ["employee", 403], ["nopayroll", 403]] as const) {
    for (const key of ["register", "components", "bank", "tax", "attendance"]) {
      expect((await (await as(who)).request.get(`/api/payroll/setup/reports/${key}/`)).status(), `${who} ${key}`).toBe(status);
    }
  }
  expect((await (await as("hr")).request.get("/api/payroll/setup/reports/register/?period_start=oops")).status()).toBe(400);
  expect((await (await as("hr")).request.get("/api/payroll/setup/reports/nothing/")).status()).toBe(404);
});
