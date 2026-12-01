import { dbQuery, expect, openSetup, test } from "./helpers";

test("Payroll Admin opens Payroll setup and the e2e database is loaded", async ({ as }) => {
  const page = await as("admin");
  await openSetup(page, "Salary components");
  await expect(page.getByRole("heading", { name: "Payroll setup" })).toBeVisible();
  await expect(page.getByText("BASIC").first()).toBeVisible();
  expect(dbQuery<string>("setting", "payment_days_divisor")).toBe("fixed_26");
});
