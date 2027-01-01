// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("./DraftsPopover", () => ({ default: () => null }));

import EmployeeDirectoryHeader from "./EmployeeDirectoryHeader";

afterEach(cleanup);

function mount(canCreate: boolean) {
  const onBulkImport = vi.fn();
  render(
    <EmployeeDirectoryHeader totalHeadcount={19} canCreate={canCreate} canUseAiAssist canExport onResumeDraft={vi.fn()} onOpenAiAssist={vi.fn()}
      onExport={vi.fn()} onBulkImport={onBulkImport} onHireEmployee={vi.fn()} canAssignManagers onAssignManagers={vi.fn()} />,
  );
  return onBulkImport;
}
const names = () => screen.getAllByRole("button").map(button => button.textContent?.trim());

describe("Employee Directory header", () => {
  it("has Bulk Import right beside Hire employee", () => {
    const onBulkImport = mount(true);
    expect(names()).toEqual(["AI Assist", "Export Excel", "Assign managers", "Bulk Import", "Hire employee"]);
    fireEvent.click(screen.getByRole("button", { name: /Bulk Import/ }));
    expect(onBulkImport).toHaveBeenCalledTimes(1);
  });

  it("offers neither to somebody who may not create employees", () => {
    mount(false);
    expect(names()).toEqual(["AI Assist", "Export Excel", "Assign managers"]);
  });
});
