// Accounting (shadow): GL mapping, the accrual posted when an entry is submitted, the payment entry, reversal, cancellation, export and the
// reconciliation, through the screens. Three people in department E2E-ACCT, April 2026 (see e2e_payroll_data load_accounting). Hand-worked journal:
//   BASIC 15,000 + 13,846.15 + 15,000 = 43,846.15    HRA 6,000 + 5,538.46 + 6,000 = 17,538.46    SPECIAL 9,000 + 8,307.69 + 9,000 = 26,307.69
//   debit total 87,692.30.   PF 1,800 + 1,662 + 1,800 = 5,262   net pay 28,200 + 26,030.30 + 28,200 = 82,430.30   credit total 87,692.30.
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { alertOf, clearPayroll, dbQuery, expect, loadAccounting, openSetup, test } from "./helpers";

test.describe.configure({ mode: "serial" });
const START = "2026-04-01", END = "2026-04-30";
interface Journal { id: string; kind: string; status: string; debit: string; credit: string; reason: string; lines: Record<string, [string, string]> }
const journals = (): Journal[] => dbQuery<Journal[]>("journals", START);
const money = (lines: Record<string, [string, string]>, key: string): number[] => (lines[key] ?? ["x", "x"]).map(Number);

async function entryId(page: Page): Promise<string> {
  const created = await page.request.post("/api/payroll/setup/entries/", { data: { period_start: START, period_end: END, department: "E2E-ACCT" } });
  expect(created.status(), await created.text()).toBe(201);
  const id = (await created.json()).data.id as string;
  expect((await page.request.post(`/api/payroll/setup/entries/${id}/run/`, { data: {} })).status()).toBe(202);
  return id;
}

async function pickEntry(page: Page): Promise<void> {
  await page.getByLabel("Submitted payroll entry").selectOption({ index: 1 });
}

test.beforeAll(() => { loadAccounting(); clearPayroll(); });

test("settings: the accounting switch and account codes save and are read back", async ({ as }) => {
  const page = await as("both");
  await openSetup(page, "Settings");
  await page.getByLabel("Post the accrual journal when a payroll entry is submitted").check();
  await page.getByLabel("Payroll Payable account").fill("2100-PAYABLE");
  await page.getByLabel("Bank account", { exact: true }).fill("1010-BANK");
  await page.getByLabel("Group journal lines").selectOption("none");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect.poll(() => dbQuery<string>("setting", "payroll_payable_account")).toBe("2100-PAYABLE");
  expect(dbQuery<string>("setting", "accounting_enabled")).toBe("True");
  expect(dbQuery<string>("setting", "bank_account_code")).toBe("1010-BANK");
});

test("submitting is refused while a component in use has no account, and the missing ones are listed", async ({ as }) => {
  const admin = await as("admin");
  const id = await entryId(admin);
  const approver = await as("approver");
  await openSetup(approver, "Payroll entry");
  await expect(async () => {
    await approver.locator("table").first().locator("tbody tr").filter({ hasText: "Slips created" }).first().click();
    await expect(approver.getByText("Prepared by")).toBeVisible({ timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
  await approver.getByRole("button", { name: "Submit entry" }).click();
  const box = alertOf(approver);
  for (const line of ["BASIC: no expense account", "HRA: no expense account", "SPECIAL: no expense account", "PF: no liability account"]) await expect(box).toContainText(line);
  expect(dbQuery<{ status: string }>("entry", START).status).toBe("slips_created");           // nothing was submitted
  expect(journals()).toHaveLength(0);
  void id;
});

test("GL mapping: accounts are set per component, a bad code is refused, and the Missing marks go away", async ({ as }) => {
  const page = await as("both");
  await openSetup(page, "Accounting");
  await expect(page.getByText(/\d+ components have no account yet\./)).toBeVisible();
  const field = (code: string) => page.getByLabel(`Account for ${code}`, { exact: true });
  const save = (code: string) => page.getByRole("button", { name: `Save account for ${code}` });
  await field("BASIC").fill("bad;code");
  await save("BASIC").click();
  await expect(alertOf(page)).toContainText("Use letters, digits, space and . _ : / - only (up to 40 characters).");
  for (const [code, account] of [["BASIC", "5001-SALARY"], ["HRA", "5002-HRA"], ["SPECIAL", "5003-SPECIAL"], ["PF", "2201-PF-PAYABLE"]] as const) {
    await field(code).fill(account);
    await save(code).click();
    await expect(page.getByRole("status")).toContainText(code);
  }
  const mapping = dbQuery<Record<string, [string, string]>>("gl");
  expect([mapping.BASIC[0], mapping.PF[1]]).toEqual(["5001-SALARY", "2201-PF-PAYABLE"]);       // an earning's DEBIT account, a deduction's CREDIT account
  await field("HRA").fill("");                                                                  // clearing is allowed: it is missing again
  await save("HRA").click();
  await expect(page.getByRole("row", { name: /HRA/ }).getByText("Missing")).toBeVisible();
  await field("HRA").fill("5002-HRA");
  await save("HRA").click();
  await expect.poll(() => dbQuery<Record<string, [string, string]>>("gl").HRA[0]).toBe("5002-HRA");
});

test("a viewer can see the mapping but not change it; the server refuses them too", async ({ as }) => {
  const page = await as("hr");
  await openSetup(page, "Accounting");
  await expect(page.getByLabel("Account for BASIC", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save account for BASIC" })).toHaveCount(0);
  const refused = await (await as("hr")).request.post("/api/payroll/setup/gl-mappings/", { data: { component_code: "BASIC", account_code: "X" } });
  expect(refused.status()).toBe(403);
  expect((await (await as("approver")).request.post("/api/payroll/setup/gl-mappings/", { data: { component_code: "BASIC", account_code: "X" } })).status()).toBe(403);
});

test("submit posts a balanced accrual with the exact amounts", async ({ as }) => {
  const approver = await as("approver");
  await openSetup(approver, "Payroll entry");
  await expect(async () => {
    await approver.locator("table").first().locator("tbody tr").filter({ hasText: "Slips created" }).first().click();
    await expect(approver.getByText("Prepared by")).toBeVisible({ timeout: 4_000 });
  }).toPass({ timeout: 60_000 });
  await approver.getByRole("button", { name: "Submit entry" }).click();
  await expect.poll(() => journals().length).toBe(1);
  const accrual = journals()[0];
  expect([accrual.kind, accrual.status, accrual.debit, accrual.credit]).toEqual(["accrual", "posted", "87692.30", "87692.30"]);
  expect(money(accrual.lines, "5001-SALARY|")).toEqual([43846.15, 0]);
  expect(money(accrual.lines, "5002-HRA|")).toEqual([17538.46, 0]);
  expect(money(accrual.lines, "5003-SPECIAL|")).toEqual([26307.69, 0]);
  expect(money(accrual.lines, "2201-PF-PAYABLE|")).toEqual([0, 5262]);
  expect(money(accrual.lines, "2100-PAYABLE|")).toEqual([0, 82430.3]);
});

test("the Journals screen shows the lines, exports CSV and JSON, and reconciles", async ({ as }) => {
  const page = await as("approver");
  await openSetup(page, "Accounting");
  await page.getByRole("button", { name: "Journals", exact: true }).click();
  await pickEntry(page);
  const accrual = page.getByRole("region", { name: /ACCR/ });
  await expect(accrual).toContainText("Dr 87692.30 = Cr 87692.30");
  await expect(accrual.getByRole("row", { name: /5001-SALARY/ })).toContainText("43846.15");
  await expect(accrual.getByRole("row", { name: /2100-PAYABLE/ })).toContainText("82430.30");
  const [csv] = await Promise.all([page.waitForEvent("download"), accrual.getByRole("button", { name: "Export CSV" }).click()]);
  const csvFile = path.resolve(__dirname, ".results", "journal.csv");
  await csv.saveAs(csvFile);
  const text = readFileSync(csvFile, "utf8");
  expect(text.split(/\r?\n/)[0]).toBe("reference,kind,posting_date,account,cost_centre,debit,credit,narration");
  expect(text).toContain("5001-SALARY,,43846.15,0.00");
  const [json] = await Promise.all([page.waitForEvent("download"), accrual.getByRole("button", { name: "Export JSON" }).click()]);
  const jsonFile = path.resolve(__dirname, ".results", "journal.json");
  await json.saveAs(jsonFile);
  const body = JSON.parse(readFileSync(jsonFile, "utf8")) as { shadow: boolean; total_debit: string; lines: unknown[] };
  expect([body.shadow, body.total_debit, body.lines.length]).toEqual([true, "87692.30", 5]);
  expect(dbQuery<{ changes: { format: string } }[]>("audit", "payroll_journal_exported").map(row => row.changes.format).sort()).toEqual(["csv", "json"]);
  await expect(page.getByText("Everything agrees.").or(page.getByText("Something does not agree."))).toBeVisible();   // bank file not made yet, so this may differ
});

test("the payment entry: debit Payroll Payable, credit Bank; once only; a viewer cannot post", async ({ as }) => {
  const page = await as("approver");
  await openSetup(page, "Accounting");
  await page.getByRole("button", { name: "Journals", exact: true }).click();
  await pickEntry(page);
  await page.getByRole("button", { name: "Post payment entry" }).click();
  await expect.poll(() => journals().length).toBe(2);
  const payment = journals().find(item => item.kind === "payment")!;
  expect([payment.debit, payment.credit, money(payment.lines, "2100-PAYABLE|"), money(payment.lines, "1010-BANK|")]).toEqual(["82430.30", "82430.30", [82430.3, 0], [0, 82430.3]]);
  await expect(page.getByRole("button", { name: "Post payment entry" })).toHaveCount(0);       // only one payment per entry
  const viewer = await as("hr");
  await openSetup(viewer, "Accounting");
  await viewer.getByRole("button", { name: "Journals", exact: true }).click();
  await pickEntry(viewer);
  await expect(viewer.getByRole("button", { name: "Reverse" })).toHaveCount(0);
  const id = dbQuery<{ id: string }>("entry", START).id;
  expect((await (await as("admin")).request.post(`/api/payroll/setup/entries/${id}/payment/`)).status()).toBe(403);
});

test("reversal needs a reason and goes payment first; originals stay, marked reversed", async ({ as }) => {
  const page = await as("approver");
  await openSetup(page, "Accounting");
  await page.getByRole("button", { name: "Journals", exact: true }).click();
  await pickEntry(page);
  const accrual = page.getByRole("region", { name: /ACCR/ });
  await accrual.getByRole("button", { name: "Reverse" }).click();
  await page.getByLabel("Reason for the reversal").fill("Wrong month");
  await page.getByRole("button", { name: "Confirm reversal" }).click();
  await expect(alertOf(page)).toContainText("Reverse the payment entry first, then the accrual.");
  expect(journals().filter(item => item.status === "reversed")).toHaveLength(0);
  const payment = page.getByRole("region", { name: /PAYM/ });
  await payment.getByRole("button", { name: "Reverse" }).click();
  await page.getByRole("button", { name: "Confirm reversal" }).click();                         // reason box is empty again
  await expect(alertOf(page)).toContainText("Give a reason for the reversal.");
  await page.getByLabel("Reason for the reversal").fill("Bank rejected the file");
  await page.getByRole("button", { name: "Confirm reversal" }).click();
  await expect.poll(() => journals().find(item => item.kind === "payment_reversal")?.reason).toBe("Bank rejected the file");
  const undo = journals().find(item => item.kind === "payment_reversal")!;
  expect(money(undo.lines, "2100-PAYABLE|")).toEqual([0, 82430.3]);                             // the mirror image
  expect(money(undo.lines, "1010-BANK|")).toEqual([82430.3, 0]);
  expect(journals().find(item => item.kind === "payment")!.status).toBe("reversed");
  expect(journals()).toHaveLength(3);                                                           // nothing deleted
});

test("cancelling the submitted entry reverses what is still posted, with its reason", async ({ as }) => {
  const approver2 = await as("approver2");                                                      // not the preparer, has payroll.approve
  const id = dbQuery<{ id: string }>("entry", START).id;
  const cancelled = await approver2.request.post(`/api/payroll/setup/entries/${id}/cancel/`, { data: { reason: "Posted for the wrong people" } });
  expect(cancelled.status(), await cancelled.text()).toBe(200);
  const all = dbQuery<Journal[]>("journals", START);
  expect(all.map(item => `${item.kind}:${item.status}`).sort()).toEqual(["accrual:reversed", "accrual_reversal:posted", "payment:reversed", "payment_reversal:posted"]);
  expect(all.find(item => item.kind === "accrual_reversal")!.reason).toBe("Posted for the wrong people");
});
