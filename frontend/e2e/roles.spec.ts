// Roles: what each kind of person can read and change, checked by calling the server directly (so a hidden button is not the only guard),
// plus what the screen shows to each of them.
import { expect, openSetup, test, type Who } from "./helpers";

type Method = "get" | "post" | "patch";
interface Case { name: string; method: Method; url: string; data?: object; expect: Partial<Record<Who, number>> }

const READ_ALL = { admin: 200, hr: 200, approver: 200, approveronly: 403, employee: 403, nopayroll: 403 };
const CASES: Case[] = [
  { name: "list salary components", method: "get", url: "/api/payroll/setup/components/", expect: READ_ALL },
  { name: "create a salary component", method: "post", url: "/api/payroll/setup/components/", data: { abbreviation: "ROLE_T", name: "Role test", formula: "base * 0.01" },
    expect: { hr: 403, approver: 403, approveronly: 403, employee: 403, nopayroll: 403 } },
  { name: "list structures", method: "get", url: "/api/payroll/setup/structures/", expect: READ_ALL },
  { name: "create a structure", method: "post", url: "/api/payroll/setup/structures/", data: { code: "ROLE-T", name: "x" }, expect: { hr: 403, approver: 403, employee: 403, nopayroll: 403 } },
  { name: "list assignments", method: "get", url: "/api/payroll/setup/assignments/", expect: READ_ALL },
  { name: "list slips", method: "get", url: "/api/payroll/setup/slips/", expect: READ_ALL },
  { name: "create a slip", method: "post", url: "/api/payroll/setup/slips/", data: {}, expect: { hr: 403, approver: 403, employee: 403, nopayroll: 403 } },
  { name: "read the entries", method: "get", url: "/api/payroll/setup/entries/", expect: { admin: 200, hr: 200, approver: 200, approveronly: 200, employee: 403, nopayroll: 403 } },
  { name: "create an entry", method: "post", url: "/api/payroll/setup/entries/", data: {}, expect: { hr: 403, approver: 403, approveronly: 403, employee: 403, nopayroll: 403 } },
  { name: "check before a run", method: "post", url: "/api/payroll/setup/entries/validate/", data: {}, expect: { hr: 403, approver: 403, employee: 403, nopayroll: 403 } },
  { name: "list employee options", method: "get", url: "/api/payroll/setup/employee-options/", expect: READ_ALL },
  { name: "list tax slabs", method: "get", url: "/api/payroll/setup/tax-slabs/", expect: READ_ALL },
  { name: "list periods", method: "get", url: "/api/payroll/setup/periods/", expect: READ_ALL },
  { name: "list additional salary", method: "get", url: "/api/payroll/setup/additional-salary/", expect: READ_ALL },
];

test("every role gets exactly the answer it should from the server", async ({ as }) => {
  const wrong: string[] = [];
  for (const item of CASES) {
    for (const [who, want] of Object.entries(item.expect) as [Who, number][]) {
      const request = (await as(who)).request;
      const response = await request[item.method](item.url, item.data ? { data: item.data } : undefined);
      // A write that is allowed answers 2xx or 400 (an empty body is refused with a message); the point is it is NOT 403.
      const ok = want === 200 ? response.status() === 200 : want === 403 ? response.status() === 403 : response.status() === want;
      if (!ok) wrong.push(`${who} ${item.method.toUpperCase()} ${item.name}: wanted ${want}, got ${response.status()}`);
    }
  }
  expect(wrong).toEqual([]);
});

test("a writer who is allowed gets a normal answer, not a refusal", async ({ as }) => {
  const request = (await as("admin")).request;
  for (const item of CASES.filter(entry => entry.method === "post")) {
    const response = await request.post(item.url, { data: item.data });
    expect(response.status(), item.name).not.toBe(403);
  }
});

test("the screen follows the permission: viewer, approver and admin see different buttons on Payroll entry", async ({ as }) => {
  const admin = await as("admin");
  await openSetup(admin, "Payroll entry");
  await expect(admin.getByRole("button", { name: "Create entry" })).toBeVisible();
  const hr = await as("hr");
  await openSetup(hr, "Payroll entry");
  await expect(hr.getByRole("button", { name: "Create entry" })).toHaveCount(0);
  const approver = await as("approver");
  await openSetup(approver, "Payroll entry");
  await expect(approver.getByRole("button", { name: "Create entry" })).toHaveCount(0);
});

test("an employee or a person without payroll access does not get the setup data", async ({ as }) => {
  for (const who of ["employee", "nopayroll"] as Who[]) {
    const page = await as(who);
    await page.goto("/dashboard/payroll/setup", { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(4000);
    const text = await page.locator("body").innerText();
    expect(text, `${who} must not see components`).not.toMatch(/Formula or amount|E2E-STD|BASIC \* 0\.5|base \* 0\.5/);
  }
});
