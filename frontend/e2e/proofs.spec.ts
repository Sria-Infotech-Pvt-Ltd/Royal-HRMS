// Exemption proofs: the employee puts a proof forward (API only: there is no employee screen for it yet), HR reviews it on the screen.
// Today (the test clock) is inside the FY 2026 proof window, 2026-12-01 to 2027-01-31, that the e2e data sets up.
import { alertOf, dbQuery, expect, loadTax, loginNow, openSetup, test } from "./helpers";

test.describe.configure({ mode: "serial" });
test.beforeAll(() => { loadTax(); });

interface Proof { section: string; declared: string; approved: string | null; status: string; remarks: string }

test("the employee's own proof: bad amounts and sections are refused, a good one is stored as pending", async ({ browser }) => {
  const page = await loginNow(browser, "taxemp");
  const submit = async (data: object) => page.request.post("/api/payroll/tax-declarations/me/proofs/", { data });
  for (const bad of [{ section_code: "80C", declared_amount: "-5" }, { section_code: "80C", declared_amount: "abc" }, { section_code: "NOPE", declared_amount: "5" }, {}]) {
    expect((await submit(bad)).status(), JSON.stringify(bad)).toBe(400);
  }
  expect(dbQuery<Proof[]>("proof", "E2E010")).toHaveLength(0);
  const good = await submit({ section_code: "80D", declared_amount: "20000" });
  expect(good.status(), await good.text()).toBe(201);
  expect(dbQuery<Proof[]>("proof", "E2E010")).toEqual([{ section: "80D", declared: "20000.00", approved: null, status: "pending", remarks: "" }]);
  await page.context().close();
});

test("HR sees the pending proof and approves it for less than declared", async ({ as }) => {
  const page = await as("taxhr");
  await openSetup(page, "Tax inputs");
  await page.getByRole("button", { name: "Exemption proofs", exact: true }).click();
  const row = page.getByRole("row", { name: /E2E010/ });
  await expect(row).toContainText("80D");
  await expect(row).toContainText("20000.00");
  await row.getByLabel("Approved amount").fill("15000");
  await row.getByRole("button", { name: "Approve" }).click();
  await expect.poll(() => dbQuery<Proof[]>("proof", "E2E010")[0]).toMatchObject({ status: "approved", approved: "15000.00" });
  await page.getByLabel("Status").selectOption("approved");
  await expect(page.getByRole("row", { name: /E2E010/ })).toContainText("15000.00");
});

test("an approved proof cannot be changed by the employee; a reviewed proof cannot be reviewed again", async ({ browser, as }) => {
  const employee = await loginNow(browser, "taxemp");
  const again = await employee.request.post("/api/payroll/tax-declarations/me/proofs/", { data: { section_code: "80D", declared_amount: "30000" } });
  expect(again.status()).toBe(400);
  expect((await again.json()).message).toContain("This proof is already approved.");
  await employee.context().close();
  const hr = await as("taxhr");
  const id = (await (await hr.request.get("/api/payroll/setup/tax-proofs/?status=approved")).json()).data.results[0].id as string;
  const second = await hr.request.post(`/api/payroll/setup/tax-proofs/${id}/approve/`, { data: {} });
  expect(second.status()).toBe(400);
  expect((await second.json()).message).toContain("Only a pending proof can be reviewed.");
});

test("a rejected proof shows the reason, and the employee can send a corrected one", async ({ browser, as }) => {
  const employee = await loginNow(browser, "taxemp");
  const sent = await employee.request.post("/api/payroll/tax-declarations/me/proofs/", { data: { section_code: "80C", declared_amount: "40000" } });
  expect(sent.status()).toBe(201);
  const page = await as("taxhr");
  await openSetup(page, "Tax inputs");
  await page.getByRole("button", { name: "Exemption proofs", exact: true }).click();
  const row = page.getByRole("row", { name: /E2E010/ }).filter({ hasText: "80C" });
  await row.getByRole("button", { name: "Reject" }).click();
  await expect(alertOf(page)).toContainText("Give a reason for rejecting the proof.");
  await row.getByLabel("Remarks").fill("Receipt is unreadable");
  await row.getByRole("button", { name: "Reject" }).click();
  await expect.poll(() => dbQuery<Proof[]>("proof", "E2E010").find(item => item.section === "80C")).toMatchObject({ status: "rejected", remarks: "Receipt is unreadable" });
  const corrected = await employee.request.post("/api/payroll/tax-declarations/me/proofs/", { data: { section_code: "80C", declared_amount: "40000" } });
  expect(corrected.status()).toBe(201);                                                         // a rejected proof goes back to pending
  expect(dbQuery<Proof[]>("proof", "E2E010").find(item => item.section === "80C")?.status).toBe("pending");
  await employee.context().close();
});

test("only the HR review permission opens the queue", async ({ as }) => {
  for (const [who, status] of [["admin", 403], ["hr", 403], ["approver", 403], ["employee", 403], ["nopayroll", 403], ["taxhr", 200]] as const) {
    expect((await (await as(who)).request.get("/api/payroll/setup/tax-proofs/")).status(), who).toBe(status);
  }
  const viewer = await as("hr");
  await openSetup(viewer, "Tax inputs");
  await viewer.getByRole("button", { name: "Exemption proofs", exact: true }).click();
  await expect(viewer.getByText("You need the tax declarations review permission to see proofs.")).toBeVisible();
});
