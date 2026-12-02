// Shared set-up for the accounting, bank file and report tests: a submitted April 2026 entry for the three people of department E2E-ACCT.
import type { Browser } from "@playwright/test";
import { clearPayroll, expect, loadAccounting, loginNow } from "./helpers";

export const PERIOD = { start: "2026-04-01", end: "2026-04-30" };

/** Clears payroll data, loads the accounting people, and returns the id of a submitted entry (made by `admin`, submitted by `approver`). */
export async function submittedEntry(browser: Browser): Promise<string> {
  loadAccounting();
  clearPayroll();
  const admin = await loginNow(browser, "admin");
  const created = await admin.request.post("/api/payroll/setup/entries/", { data: { period_start: PERIOD.start, period_end: PERIOD.end, department: "E2E-ACCT" } });
  expect(created.status(), await created.text()).toBe(201);
  const id = (await created.json()).data.id as string;
  expect((await admin.request.post(`/api/payroll/setup/entries/${id}/run/`, { data: {} })).status()).toBe(202);
  const approver = await loginNow(browser, "approver");
  const submitted = await approver.request.post(`/api/payroll/setup/entries/${id}/submit/`, { data: { acknowledge_failed: true } });
  expect(submitted.status(), await submitted.text()).toBe(200);
  await admin.context().close();
  await approver.context().close();
  return id;
}
