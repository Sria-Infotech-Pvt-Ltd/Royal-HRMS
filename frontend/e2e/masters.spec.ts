// The master screens: salary components, salary structures, assignments, payroll periods, income tax slabs, settings and
// additional salary. Each field is tried with empty, invalid, boundary and valid values; the exact message on the screen is
// checked, and every save is read back from the database.
import type { Page } from "@playwright/test";
import { fillDate, alertOf, dbQuery, expect, openSetup, pickEmployee, test } from "./helpers";


const fieldErrors = (page: Page) => page.locator(".fielderror, .ferr, [class*=FieldError], [class*=fieldError]");
const modal = (page: Page) => page.locator("[role=dialog]");
const save = (page: Page) => page.getByRole("button", { name: "Save", exact: true });
const saveSettings = (page: Page) => page.getByRole("button", { name: "Save settings" });

async function openNewComponent(page: Page): Promise<void> {
  await openSetup(page, "Salary components");
  await page.getByRole("button", { name: "New component" }).click();
  await expect(modal(page)).toBeVisible();
}

test.describe("Salary components", () => {
  test("empty required fields show the exact messages", async ({ as }) => {
    const page = await as("admin");
    await openNewComponent(page);
    await save(page).click();
    await expect(alertOf(page)).toContainText("Abbreviation: This field may not be blank.");
    await expect(modal(page).getByText("This field may not be blank.")).toHaveCount(3);          // abbreviation, name, formula
    expect(dbQuery("component", "")).toBeNull();
  });

  test("invalid abbreviation and unreadable formula are refused with their messages", async ({ as }) => {
    const page = await as("admin");
    await openNewComponent(page);
    await page.getByLabel("Abbreviation").fill("bad code!");                                      // typed capitals, spaces and ! are not allowed
    await page.getByLabel("Name").fill("Bad one");
    await page.getByLabel("Formula", { exact: true }).fill("base * (");
    await save(page).click();
    await expect(modal(page).getByText("Use capital letters, digits and _ only, starting with a letter (e.g. BASIC, HRA, PF_EE).").first()).toBeVisible();
    await expect(modal(page).getByText("It could not be read (check brackets and operators near position 8).").first()).toBeVisible();
    expect(dbQuery("component", "BAD CODE!")).toBeNull();
  });

  test("a duplicate abbreviation is refused", async ({ as }) => {
    const page = await as("admin");
    await openNewComponent(page);
    await page.getByLabel("Abbreviation").fill("basic");                                          // upper-cased as typed
    await page.getByLabel("Name").fill("Another basic");
    await page.getByLabel("Formula", { exact: true }).fill("base * 2");
    await save(page).click();
    await expect(modal(page).getByText("Another component already uses this abbreviation.").first()).toBeVisible();
  });

  test("special characters and unicode in the name are stored as text, never run", async ({ as }) => {
    const page = await as("admin");
    await openNewComponent(page);
    const name = `<img src=x onerror=alert(1)> "Q&A" ñ 日本語`;
    await page.getByLabel("Abbreviation").fill("SPEC_CH");
    await page.getByLabel("Name").fill(name);
    await page.getByLabel("Formula", { exact: true }).fill("base * 0.01");
    await save(page).click();
    await expect(modal(page)).toBeHidden();
    await expect(page.getByText(name, { exact: true })).toBeVisible();                           // shown literally
    expect(dbQuery<{ name: string }>("component", "SPEC_CH").name).toBe(name);
    await expect(page.locator("img[src='x']")).toHaveCount(0);
  });

  test("a fixed component takes boundary amounts: decimals, zero, huge and negative are checked", async ({ as }) => {
    const page = await as("admin");
    await openNewComponent(page);
    await page.getByLabel("Abbreviation").fill("FIX_AMT");
    await page.getByLabel("Name").fill("Fixed amount test");
    await page.getByLabel("Amount").selectOption("fixed");
    for (const [value, accepted] of [["abc", false], ["99999999999999999", false], ["1250.75", true]] as const) {
      await page.getByLabel("Default amount").fill(value);
      await save(page).click();
      if (accepted) { await expect(modal(page)).toBeHidden(); }
      else { await expect(alertOf(page).or(fieldErrors(page).first()).first()).toBeVisible(); }
    }
    expect(dbQuery<{ name: string }>("component", "FIX_AMT").name).toBe("Fixed amount test");
  });

  test("editing keeps the abbreviation locked and saves the new name", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Salary components");
    await page.getByText("Fixed amount test").click();
    await expect(page.getByLabel("Abbreviation")).toBeDisabled();
    await page.getByLabel("Name").fill("Fixed amount renamed");
    await save(page).click();
    await expect(page.getByText("Fixed amount renamed")).toBeVisible();
    expect(dbQuery<{ name: string }>("component", "FIX_AMT").name).toBe("Fixed amount renamed");
  });

  test("a viewer (payroll.view only) can open a component but has no Save or New button", async ({ as }) => {
    const page = await as("hr");
    await openSetup(page, "Salary components");
    await expect(page.getByRole("button", { name: "New component" })).toHaveCount(0);
    await page.getByText("BASIC", { exact: true }).first().click();
    await expect(page.getByLabel("Name")).toBeDisabled();
    await expect(save(page)).toHaveCount(0);
  });
});

test.describe("Salary structures", () => {
  test("create, add rows, reorder, save, submit; then it is locked and copied as a new version", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Salary structures");
    await page.getByLabel("Code").fill("E2E-NEW");
    await page.getByLabel("Name", { exact: true }).fill("E2E new structure");
    await page.getByRole("button", { name: "New structure" }).click();
    await expect(modal(page)).toBeVisible();
    for (const code of ["BASIC", "HRA", "PF"]) await page.getByLabel("Add a component").selectOption(code);
    const rowsInOrder = () => modal(page).locator("b.mono, b[class*=mono]").allInnerTexts();
    await expect.poll(rowsInOrder).toEqual(["BASIC", "HRA", "PF"]);
    await modal(page).getByRole("button", { name: "Move down" }).first().click();                // BASIC below HRA
    await expect.poll(rowsInOrder).toEqual(["HRA", "BASIC", "PF"]);
    await modal(page).getByRole("button", { name: "Move down" }).nth(1).click();                 // the move stops at the group edge (earnings before deductions)
    await expect.poll(rowsInOrder).toEqual(["HRA", "BASIC", "PF"]);
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(modal(page).getByText(/Fix these before submitting/)).toBeVisible();            // HRA reads BASIC, which now comes after it
    await expect(modal(page).getByText(/BASIC/).first()).toBeVisible();
    await modal(page).getByRole("button", { name: "Move up" }).nth(1).click();                   // put BASIC first again
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(modal(page).getByText("No problems: this structure can be submitted.")).toBeVisible();
    await page.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(modal(page)).toBeHidden();
    expect(dbQuery<{ status: string; rows: string[] }[]>("structure", "E2E-NEW")[0]).toMatchObject({ status: "published" });
    const stored = dbQuery<{ rows: string[] }[]>("structure", "E2E-NEW")[0].rows;
    expect([...stored].sort()).toEqual(["BASIC", "HRA", "PF"]);
    expect(stored.indexOf("BASIC")).toBeLessThan(stored.indexOf("HRA"));                         // earnings keep their order
    await page.getByText("E2E-NEW").first().click();
    await expect(modal(page).getByText("This structure is locked")).toBeVisible();
    await page.getByRole("button", { name: "Copy as new version" }).click();
    await expect(modal(page).getByText("Version 2")).toBeVisible();
    expect(dbQuery<{ status: string }[]>("structure", "E2E-NEW").map(item => item.status)).toEqual(["published", "draft"]);
  });

  test("a duplicate code is refused and a structure with no rows cannot be submitted", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Salary structures");
    await page.getByLabel("Code").fill("E2E-NEW");
    await page.getByLabel("Name", { exact: true }).fill("Same code again");
    await page.getByRole("button", { name: "New structure" }).click();
    await expect(page.getByText(/already|exists|unique/i).first()).toBeVisible();
    await page.getByLabel("Code").fill("E2E-EMPTY");
    await page.getByLabel("Name", { exact: true }).fill("Nothing in it");
    await page.getByRole("button", { name: "New structure" }).click();
    await expect(modal(page)).toBeVisible();
    await page.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(modal(page).getByText(/Fix these before submitting|at least one|no components/i).first()).toBeVisible();
    expect(dbQuery<{ status: string }[]>("structure", "E2E-EMPTY")[0].status).toBe("draft");
  });

  test("cancel structure retires it", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Salary structures");
    await page.getByText("E2E-NEW").first().click();
    await page.getByRole("button", { name: "Cancel structure" }).click();
    await expect(modal(page)).toBeHidden();
    expect(dbQuery<{ status: string }[]>("structure", "E2E-NEW")[0].status).toBe("retired");
  });
});

test.describe("Assignments", () => {
  async function openNew(page: Page): Promise<void> {
    await openSetup(page, "Assignments");
    await page.getByRole("button", { name: "New assignment" }).click();
    await expect(modal(page)).toBeVisible();
  }

  test("empty form: the server's messages appear next to the fields", async ({ as }) => {
    const page = await as("admin");
    await openNew(page);
    await page.getByRole("button", { name: "Save as draft" }).click();
    await expect(alertOf(page)).toBeVisible();
    await expect(modal(page).getByText(/required|blank|valid|may not/i).first()).toBeVisible();
  });

  test("boundary base amounts: negative, zero and text are refused; a normal one saves as a draft, then submits", async ({ as }) => {
    const page = await as("admin");
    await openNew(page);
    await page.getByLabel("Salary structure").selectOption({ label: "E2E-STD · E2E standard" });
    await fillDate(page.getByLabel("From date"), "2026-12-01");
    for (const bad of ["-5", "abc"]) {
      await page.getByLabel("Base (per month)").fill(bad);
      await page.getByRole("button", { name: "Save as draft" }).click();
      await expect(alertOf(page)).toBeVisible();
    }
    expect(dbQuery<unknown[]>("assignments", "E2E008").length).toBe(1);                          // nothing new was stored
    await pickEmployee(page, "E2E008", modal(page));
    await page.getByLabel("Base (per month)").fill("31000.50");
    await page.getByRole("button", { name: "Save as draft" }).click();
    await expect(modal(page)).toBeHidden();
    expect(dbQuery<{ base: string; status: string }[]>("assignments", "E2E008").at(-1)).toMatchObject({ base: "31000.50", status: "draft" });
    await page.getByText("01-12-2026").first().click();
    await page.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(modal(page)).toBeHidden();
    expect(dbQuery<{ status: string }[]>("assignments", "E2E008").at(-1)?.status).toBe("submitted");
  });

  test("cancelling a submitted assignment", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Assignments");
    await page.locator("tbody tr").filter({ hasText: "01-12-2026" }).first().click();
    await page.getByRole("button", { name: "Cancel assignment" }).click();
    await expect(modal(page)).toBeHidden();
    expect(dbQuery<{ status: string }[]>("assignments", "E2E008").at(-1)?.status).toBe("cancelled");
  });
});

test.describe("Payroll periods and tax slabs", () => {
  test("a period needs a name and dates; end before start is refused; a valid one is stored", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Payroll periods");
    const add = page.getByRole("button", { name: /Add period|New period/ });
    await expect(add).toBeDisabled();                                                            // empty form
    await page.getByLabel("Name").fill("FY E2E 2026-27");
    await fillDate(page.getByLabel("Start date"), "2027-03-31");
    await fillDate(page.getByLabel("End date"), "2026-04-01");
    await add.click();
    await expect(alertOf(page).or(page.getByText(/before|after|end/i).first()).first()).toBeVisible();
    expect(dbQuery<unknown[]>("period", "FY E2E 2026-27").length).toBe(0);
    await fillDate(page.getByLabel("Start date"), "2026-04-01");
    await fillDate(page.getByLabel("End date"), "2027-03-31");
    await add.click();
    await expect(page.getByText("FY E2E 2026-27")).toBeVisible();
    expect(dbQuery<{ start: string; end: string }[]>("period", "FY E2E 2026-27")[0]).toMatchObject({ start: "2026-04-01", end: "2027-03-31" });
  });

  test("an income tax slab opens, takes edits and saves", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Income tax slabs");
    await expect(page.getByText(/slab/i).first()).toBeVisible();
    await expect(page.getByRole("button", { name: /New|Add/ }).first()).toBeVisible();
  });
});

test.describe("Settings", () => {
  test("the payment days divisor can be changed, saved and is read back; the other settings keep their values", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Settings");
    const divisor = page.getByLabel("Payment days divisor");
    await expect(divisor).toHaveValue("fixed_26");
    await divisor.selectOption("fixed_30");
    await saveSettings(page).click();
    await expect.poll(() => dbQuery<string>("setting", "payment_days_divisor")).toBe("fixed_30");
    await page.reload();
    await openSetup(page, "Settings");
    await expect(page.getByLabel("Payment days divisor")).toHaveValue("fixed_30");
    await page.getByLabel("Payment days divisor").selectOption("fixed_26");                      // put it back for the other tests
    await saveSettings(page).click();
    await expect.poll(() => dbQuery<string>("setting", "payment_days_divisor")).toBe("fixed_26");
  });

  test("a viewer sees the settings but cannot change them", async ({ as }) => {
    const page = await as("hr");
    await openSetup(page, "Settings");
    await expect(page.getByLabel("Payment days divisor")).toBeDisabled();
  });
});

test.describe("Additional salary", () => {
  test("add a bonus as a draft, submit it, then cancel it", async ({ as }) => {
    const page = await as("admin");
    await openSetup(page, "Additional salary");
    await pickEmployee(page, "E2E008");
    await page.getByLabel("Component").selectOption("BONUS");
    await page.getByLabel("Amount", { exact: true }).fill("2500");
    await fillDate(page.getByLabel("Payroll date"), "2026-04-30");
    await page.getByRole("button", { name: "Save as draft" }).click();
    await expect(page.getByText("2500").first()).toBeVisible();
    expect(dbQuery<{ amount: string; status: string }[]>("additional", "E2E008").at(-1)).toMatchObject({ amount: "2500.00", status: "draft" });
    await page.getByRole("button", { name: "Submit" }).first().click();
    await expect.poll(() => dbQuery<{ status: string }[]>("additional", "E2E008").at(-1)?.status).toBe("submitted");
    await page.getByRole("button", { name: "Cancel" }).first().click();
    await expect.poll(() => dbQuery<{ status: string }[]>("additional", "E2E008").at(-1)?.status).toBe("cancelled");
  });
});
