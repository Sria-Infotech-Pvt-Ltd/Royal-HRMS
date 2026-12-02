// Bank transfer file (shadow): templates, a masked preview, generating and downloading the file, who is left out, versions, and who may do what.
// Three people in department E2E-ACCT: E2E001 (28,200.00), E2E004 (26,030.30) with fictional bank details, and E2E008 with NONE.
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { alertOf, dbQuery, expect, openSetup, test } from "./helpers";
import { submittedEntry } from "./entrySetup";

test.describe.configure({ mode: "serial" });
let entry = "";
interface BankFile { version: number; rows: number; total: string; excluded: { withheld: number; no_net_pay: number; no_bank_details: number }; reason: string; by: string }
const files = (): BankFile[] => dbQuery<BankFile[]>("bank_files", "2026-04-01");
const FULL_NUMBERS = ["111122223333", "444455556666"];

test.beforeAll(async ({ browser }) => { entry = await submittedEntry(browser); });

async function chooseFile(page: Page): Promise<void> {
  await openSetup(page, "Bank file");
  await page.getByLabel("Submitted payroll entry").selectOption({ index: 1 });
  await page.getByLabel("Bank file template").selectOption({ label: "GENERIC-NEFT · Generic NEFT (CSV)" });
}

test("the generic NEFT template is there", async ({ as }) => {
  const page = await as("approver");
  await openSetup(page, "Bank file");
  await expect(page.getByLabel("Bank file template").locator("option", { hasText: "GENERIC-NEFT" })).toHaveCount(1);
});

test("template editor: bad headers, sources, date format and file name are refused with their messages", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Bank file");
  await page.getByRole("button", { name: "New template" }).click();
  const modal = page.locator("[role=dialog]");
  await modal.getByLabel("Code").fill("bank-x");
  await modal.getByLabel("Name", { exact: true }).fill("Bank X");
  await modal.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toContainText("Column 1: the header must be 1 to 60 characters.");
  await modal.getByLabel("Column header", { exact: true }).first().fill("Account");
  await modal.getByLabel("Date format").fill("no directives here");
  await modal.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toContainText("The date format is not valid (for example %d-%m-%Y).");
  await modal.getByLabel("Date format").fill("%Y%m%d");
  await modal.getByLabel("File name").fill("{bad}.csv");
  await modal.getByRole("button", { name: "Save", exact: true }).click();
  await expect(alertOf(page)).toContainText("The file name may only use {code}, {period}, {version}.");
  await modal.getByLabel("File name").fill("x_{period}_{version}.txt");
  await modal.getByLabel("File type").selectOption("txt");
  await modal.getByRole("button", { name: "+ Add column" }).click();
  await modal.getByLabel("Column header", { exact: true }).nth(1).fill("Amount");
  await modal.getByLabel("Column source", { exact: true }).nth(1).selectOption("amount");
  await modal.getByRole("button", { name: "Save", exact: true }).click();
  await expect(modal).toBeHidden();
  await expect(page.getByLabel("Bank file template").locator("option", { hasText: "BANK-X" })).toHaveCount(1);
});

test("a viewer or an editor cannot change templates in a way the server accepts without permission", async ({ as }) => {
  const body = { code: "NOPE", name: "x", columns: [{ header: "A", source: "amount" }] };
  expect((await (await as("hr")).request.post("/api/payroll/setup/bank-templates/", { data: body })).status()).toBe(403);
  expect((await (await as("approver")).request.post("/api/payroll/setup/bank-templates/", { data: body })).status()).toBe(403);
  expect((await (await as("employee")).request.get("/api/payroll/setup/bank-templates/")).status()).toBe(403);
});

test("the preview masks every account number and says who is left out", async ({ as }) => {
  const page = await as("approver");
  await chooseFile(page);
  const preview = page.getByRole("region", { name: "Bank file preview" });
  await expect(preview).toContainText("2 people");
  await expect(preview).toContainText("total 54230.30");
  await expect(preview).toContainText("1 no bank details");
  await expect(preview.getByRole("row", { name: /E2E001/ })).toContainText("********3333");
  await expect(preview.getByRole("row", { name: /E2E004/ })).toContainText("********6666");
  await expect(preview.getByRole("row", { name: /E2E008/ })).toHaveCount(0);                   // left out: no bank details
  const text = await page.locator("body").innerText();
  for (const number of FULL_NUMBERS) expect(text).not.toContain(number);
});

test("generating needs payroll.approve; the file holds the full numbers, the screen and the log never do", async ({ as }) => {
  const viewer = await as("hr");
  await chooseFile(viewer);
  await expect(viewer.getByRole("button", { name: "Make and download the file" })).toHaveCount(0);
  const template = (await (await viewer.request.get("/api/payroll/setup/bank-templates/?page_size=100")).json()).data.results.find((item: { code: string }) => item.code === "GENERIC-NEFT").id as string;
  expect((await (await as("admin")).request.post(`/api/payroll/setup/entries/${entry}/bank-files/`, { data: { template } })).status()).toBe(403);   // payroll.edit alone

  const page = await as("approver");
  await chooseFile(page);
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Make and download the file" }).click()]);
  const file = path.resolve(__dirname, ".results", "bank-file.csv");
  await download.saveAs(file);
  const lines = readFileSync(file, "utf8").split(/\r?\n/).filter(Boolean);
  expect(lines[0]).toBe("Sr No,Beneficiary Name,Beneficiary Account Number,IFSC,Amount,Payment Date,Narration");
  expect(lines[1]).toBe("1,Asha Fictional,111122223333,FAKE0001234,28200.00,30-04-2026,Salary Apr 2026");
  expect(lines[2]).toBe("2,Dev Fictional,444455556666,FAKE0001234,26030.30,30-04-2026,Salary Apr 2026");
  expect(lines).toHaveLength(3);                                                                // E2E008 has no bank details and is not in the file
  expect(files()).toEqual([expect.objectContaining({ version: 1, rows: 2, total: "54230.30", excluded: { withheld: 0, no_net_pay: 0, no_bank_details: 1 }, by: "e2e-approver@e2e.example.com" })]);
  const screen = await page.locator("body").innerText();
  for (const number of FULL_NUMBERS) expect(screen).not.toContain(number);
  const logged = dbQuery<string>("audit_text", "payroll_bank_file");
  for (const number of FULL_NUMBERS) expect(logged).not.toContain(number);
  expect(dbQuery<unknown[]>("audit", "payroll_bank_file_generated")).toHaveLength(1);
});

test("a second version needs a reason", async ({ as }) => {
  const page = await as("approver");
  await chooseFile(page);
  await page.getByRole("button", { name: "Make and download the file" }).click();
  await expect(alertOf(page)).toContainText("Give a reason for making another version of this bank file.");
  expect(files()).toHaveLength(1);
  await page.getByLabel("Reason for another version").fill("Bank asked for a fresh copy");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Make and download the file" }).click()]);
  expect(download.suggestedFilename()).toBe("neft_salary_2026-04_v2.csv");
  expect(files().map(item => [item.version, item.reason])).toEqual([[1, ""], [2, "Bank asked for a fresh copy"]]);
  await expect(page.getByRole("region", { name: "Files made" }).getByRole("row")).toHaveCount(3);          // header + two versions
});

test("the download link works again for approvers and is refused for everyone else", async ({ as }) => {
  const page = await as("approver");
  await chooseFile(page);
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download again" }).first().click()]);
  expect(download.suggestedFilename()).toBe("neft_salary_2026-04_v2.csv");                       // the newest version is listed first
  const list = await (await page.request.get(`/api/payroll/setup/entries/${entry}/bank-files/`)).json();
  const id = list.data.results[0].id as string;
  for (const who of ["admin", "hr", "employee", "nopayroll"] as const) {
    expect((await (await as(who)).request.get(`/api/payroll/setup/bank-files/${id}/download/`)).status(), who).toBe(403);
  }
  expect(dbQuery<unknown[]>("audit", "payroll_bank_file_downloaded").length).toBeGreaterThanOrEqual(2);
});

test("a bank file cannot be made for an entry that is not submitted", async ({ as }) => {
  const admin = await as("admin");
  const draft = await admin.request.post("/api/payroll/setup/entries/", { data: { period_start: "2026-05-01", period_end: "2026-05-31", department: "E2E-ACCT" } });
  const id = (await draft.json()).data.id as string;
  const template = (await (await admin.request.get("/api/payroll/setup/bank-templates/?page_size=100")).json()).data.results[0].id as string;
  const response = await (await as("approver")).request.post(`/api/payroll/setup/entries/${id}/bank-files/`, { data: { template } });
  expect(response.status()).toBe(400);
  expect((await response.json()).message).toContain("A bank file can only be made for a submitted entry.");
});
