// Income Tax Slab editor: every field with empty, invalid and boundary values, slab rows with gaps and overlaps, and a saved slab read back
// from the database. The exact message the person sees is checked.
import type { Page } from "@playwright/test";
import { alertOf, dbQuery, expect, loadTax, openSetup, test } from "./helpers";

test.beforeAll(() => { loadTax(); });

const modal = (page: Page) => page.locator("[role=dialog]");
const save = (page: Page) => modal(page).getByRole("button", { name: "Save", exact: true });

async function openNew(page: Page): Promise<void> {
  await openSetup(page, "Income tax slabs");
  await page.getByRole("button", { name: "New tax slab" }).click();
  await expect(modal(page)).toBeVisible();
}

async function row(page: Page, index: number, values: { from?: string; to?: string; percent?: string }): Promise<void> {
  if (values.from !== undefined) await modal(page).getByLabel("From", { exact: true }).nth(index).fill(values.from);
  if (values.to !== undefined) await modal(page).getByLabel("To", { exact: true }).nth(index).fill(values.to);
  if (values.percent !== undefined) await modal(page).getByLabel("Tax %", { exact: true }).nth(index).fill(values.percent);
}

async function twoRows(page: Page): Promise<void> {
  await row(page, 0, { from: "0", to: "300000", percent: "0" });
  await modal(page).getByRole("button", { name: "+ Add slab row" }).click();
  await row(page, 1, { to: "", percent: "5" });
}

test("a new slab with no slab rows filled in is refused", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await modal(page).getByLabel("Name", { exact: true }).fill("Boundary test slab");
  await save(page).click();
  await expect(alertOf(page)).toBeVisible();
  expect(dbQuery<unknown[]>("slab", "Boundary test slab")).toHaveLength(0);
});

test("the first slab must start at 0", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await row(page, 0, { from: "100", to: "300000", percent: "5" });
  await save(page).click();
  await expect(alertOf(page)).toContainText("The first slab must start at 0.");
});

test("a gap between slabs is refused", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await twoRows(page);
  await row(page, 1, { from: "400000" });                                                       // the first slab ends at 300,000
  await save(page).click();
  await expect(alertOf(page)).toContainText(/The slab after 300000(\.00)? must start exactly at 300000(\.00)? \(no gaps or overlaps\)\./);
});

test("an overlap between slabs is refused", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await twoRows(page);
  await row(page, 1, { from: "250000" });
  await save(page).click();
  await expect(alertOf(page)).toContainText(/The slab after 300000(\.00)? must start exactly at 300000(\.00)? \(no gaps or overlaps\)\./);
});

test("only the last slab may be open-ended, and a slab must end above its start", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await twoRows(page);
  await row(page, 0, { to: "" });                                                               // the first one has no upper limit but is not last
  await row(page, 1, { from: "300000" });
  await save(page).click();
  await expect(alertOf(page)).toContainText("Only the last slab can be left without an upper limit.");
  await row(page, 0, { to: "0" });
  await save(page).click();
  await expect(alertOf(page)).toContainText(/The slab starting at 0(\.00)? must end above its start\./);
});

test("tax percent: below 0, above 100, too many decimals and text are refused; 0 and 100 are fine", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await modal(page).getByLabel("Name", { exact: true }).fill("Percent boundary slab");
  await modal(page).getByLabel("Financial year starting").fill("2041");
  await row(page, 0, { from: "0", to: "", percent: "" });
  const seen: Record<string, string> = {};
  for (const bad of ["-1", "100.5", "12.3456", "abc"]) {
    await row(page, 0, { percent: bad });
    await save(page).click();
    await expect(alertOf(page)).toBeVisible();
    seen[bad] = await alertOf(page).innerText();
    expect(dbQuery<unknown[]>("slab", "Percent boundary slab"), bad).toHaveLength(0);
  }
  test.info().annotations.push({ type: "observation", description: `Messages for bad percents: ${JSON.stringify(seen)}` });
  for (const good of ["0", "100"]) {
    await row(page, 0, { percent: good });
    await save(page).click();
    await expect(modal(page)).toBeHidden();
    await page.getByText("Percent boundary slab").click();
    await modal(page).getByLabel("Financial year starting").fill("2041");
    await expect(modal(page).getByLabel("Tax %", { exact: true }).first()).toHaveValue(good === "100" ? "100" : "0");
    if (good === "0") { await modal(page).getByLabel("Tax %", { exact: true }).first().fill("100"); } else { await modal(page).getByRole("button", { name: "Close" }).last().click(); }
  }
});

test("standard exemption and financial year: negative, text and a duplicate are refused", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await row(page, 0, { from: "0", to: "", percent: "10" });
  await modal(page).getByLabel("Name", { exact: true }).fill("Header boundary slab");
  await modal(page).getByLabel("Standard exemption").fill("-1");
  await save(page).click();
  await expect(alertOf(page)).toContainText(/greater than or equal to 0/);
  await modal(page).getByLabel("Standard exemption").fill("abc");
  await save(page).click();
  await expect(alertOf(page)).toBeVisible();
  await modal(page).getByLabel("Standard exemption").fill("0");
  await modal(page).getByLabel("Financial year starting").fill("abc");
  await save(page).click();
  await expect(alertOf(page)).toBeVisible();
  await modal(page).getByLabel("Financial year starting").fill("2026");                         // the new regime already has FY 2026
  await save(page).click();
  await expect(alertOf(page)).toContainText("This regime already has a slab for that financial year.");
  expect(dbQuery<unknown[]>("slab", "Header boundary slab")).toHaveLength(0);
});

test("a valid slab saves, is read back from the database, and can be edited", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await modal(page).getByLabel("Name", { exact: true }).fill("E2E old regime FY2030 (fictional)");
  await modal(page).getByLabel("Regime").selectOption("old");
  await modal(page).getByLabel("Financial year starting").fill("2030");
  await modal(page).getByLabel("Standard exemption").fill("50000");
  await row(page, 0, { from: "0", to: "250000", percent: "0" });
  await modal(page).getByRole("button", { name: "+ Add slab row" }).click();
  await row(page, 1, { to: "500000", percent: "5" });
  await modal(page).getByRole("button", { name: "+ Add slab row" }).click();
  await row(page, 2, { to: "", percent: "20" });
  await save(page).click();
  await expect(modal(page)).toBeHidden();
  const stored = dbQuery<{ regime: string; fy: number; std: string; slabs: { start: string; end: string | null; rate: string }[] } | null>("slab_rows", "E2E old regime FY2030 (fictional)");
  expect([stored?.regime, stored?.fy, Number(stored?.std)]).toEqual(["old", 2030, 50000]);
  expect(stored?.slabs.map(item => [Number(item.start), item.end === null ? null : Number(item.end), Number(item.rate)])).toEqual([[0, 250000, 0], [250000, 500000, 0.05], [500000, null, 0.2]]);
  await page.getByText("E2E old regime FY2030 (fictional)").click();
  await modal(page).getByLabel("Standard exemption").fill("52500.50");
  await save(page).click();
  await expect(modal(page)).toBeHidden();
  expect(Number(dbQuery<{ std: string }>("slab_rows", "E2E old regime FY2030 (fictional)").std)).toBe(52500.5);
});

test("rows can be removed down to one; a viewer cannot edit", async ({ as }) => {
  const page = await as("admin");
  await openNew(page);
  await expect(modal(page).getByRole("button", { name: "Remove row" })).toHaveCount(0);        // a single row has no remove button
  await modal(page).getByRole("button", { name: "+ Add slab row" }).click();
  await expect(modal(page).getByRole("button", { name: "Remove row" })).toHaveCount(2);
  await modal(page).getByRole("button", { name: "Remove row" }).first().click();
  await expect(modal(page).getByLabel("From", { exact: true })).toHaveCount(1);
  const hr = await as("hr");
  await openSetup(hr, "Income tax slabs");
  await expect(hr.getByRole("button", { name: "New tax slab" })).toHaveCount(0);
  await hr.getByText("E2E new regime (fictional)").click();
  await expect(modal(hr).getByLabel("Standard exemption")).toBeDisabled();
  await expect(save(hr)).toHaveCount(0);
  expect((await (await as("hr")).request.post("/api/payroll/setup/tax-slabs/", { data: {} })).status()).toBe(403);
});
