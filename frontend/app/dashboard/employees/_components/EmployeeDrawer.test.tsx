// @vitest-environment jsdom
// The employee panel while its employee gets a new ID (confirmation after probation): the old ID disappears without closing the panel.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const asked: string[] = [];
let detail: Record<string, unknown> | null = null;

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/" }));
vi.mock("@/lib/clientApi", () => ({ default: { post: vi.fn(), get: vi.fn() } }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => vi.fn(), usePromptDialog: () => vi.fn() }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    if (url) asked.push(url);
    return { data: url && /^\/employees\/[^/]+\/$/.test(url) ? detail : null, loading: false, error: null, status: null, refetch: vi.fn(), refetchQuietly: vi.fn() };
  },
}));

import EmployeeDrawer from "./EmployeeDrawer";
import type { Employee } from "../_data";

const INTERN = {
  id: "EMP0001", code: "EMP0001", uuid: "u-1", firstName: "Asha", lastName: "Verma", email: "asha@example.com", employeeType: "Intern", designation: "Developer", department: "Mobile", status: "active",
} as Employee;

afterEach(() => { cleanup(); asked.length = 0; });

it("shows the new ID everywhere as soon as the server has it", async () => {
  detail = { employee_id: "7700001", employee_type: "Permanent" };
  render(<EmployeeDrawer employee={INTERN} onClose={vi.fn()} />);
  expect(await screen.findByText(/^7700001 · Developer$/)).toBeTruthy();
  expect(screen.queryByText(/EMP0001/)).toBeNull();
  expect(asked).toContain("/payroll/employee-salary/history/7700001/");     // everything on the panel now asks with the new ID
});

it("leaves an employee whose ID did not change alone", () => {
  detail = { employee_id: "EMP0001", employee_type: "Intern" };
  render(<EmployeeDrawer employee={INTERN} onClose={vi.fn()} />);
  expect(screen.getByText(/^EMP0001 · Developer$/)).toBeTruthy();
});
