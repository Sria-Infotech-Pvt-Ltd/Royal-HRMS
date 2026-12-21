// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

// The page shell is real; every tab and the wizard itself are stubs, so this checks only what Run Payroll opens.
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => ({ is_superuser: true, branch: "" }) }));
vi.mock("./PayrollDashboard", () => ({ default: () => null }));
vi.mock("./BranchStatusOverview", () => ({ default: () => null }));
vi.mock("./PayrollReports", () => ({ default: () => null }));
vi.mock("./PayrollAnalytics", () => ({ default: () => null }));
vi.mock("./SalarySetupTab", () => ({ default: () => null }));
vi.mock("./PayrollAdjustments", () => ({ default: () => null }));
vi.mock("./RunPayrollWizard", () => ({ default: () => <div data-testid="wizard">wizard</div> }));
const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import PayrollDetailClient from "./PayrollDetailClient";

afterEach(() => { cleanup(); post.mockReset(); });

describe("Run Payroll", () => {
  it("opens the payroll workflow directly, with no processing-method choice", () => {
    render(<PayrollDetailClient />);
    fireEvent.click(screen.getByRole("button", { name: /Run Payroll/ }));

    expect(screen.getByTestId("wizard")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText(/Attendance Based/)).toBeNull();
    expect(screen.queryByText(/Without Attendance/)).toBeNull();
    expect(post).not.toHaveBeenCalled();   // the run is created on Period Setup, not by opening the workflow
  });
});
