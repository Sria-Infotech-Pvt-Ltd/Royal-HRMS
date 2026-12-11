// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { OrgUnit } from "@/types/orgStructure";

const confirmDialog = vi.fn();
vi.mock("@/components/DialogProvider", () => ({ confirmDialog: (message: string) => confirmDialog(message) }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_m, key: string) => vars?.[key] ?? "") }));

import OrgDetail from "./OrgDetail";

const unit = (over: Partial<OrgUnit> = {}): OrgUnit => ({
  id: "u1", name: "QA Demo Personas", code: "", parent: null, cost_center: "", is_active: true, is_department_level: false,
  position_count: 0, child_count: 0, created_at: "", updated_at: "", ...over,
});

function mount(orgUnit: OrgUnit, extra: { canEdit?: boolean } = {}) {
  const onDeactivateUnit = vi.fn();
  const onReactivateUnit = vi.fn();
  render(
    <OrgDetail
      selected={{ type: "unit", id: orgUnit.id }} units={[orgUnit]} positions={[]} jobs={[]} branches={[]} canEdit={extra.canEdit ?? true}
      placementHistory={[]} placementHistoryLoading={false} onSelect={vi.fn()} onAddSubUnit={vi.fn()} onDeleteUnit={vi.fn()}
      onDeactivateUnit={onDeactivateUnit} onReactivateUnit={onReactivateUnit} onAddPosition={vi.fn()} onAssign={vi.fn()} onVacate={vi.fn()}
      onDeactivate={vi.fn()} canManagePermissions={false} onPermissions={vi.fn()} onReactivate={vi.fn()} canDelete onDelete={vi.fn()}
      onCancelScheduled={vi.fn()} onUnitField={vi.fn()} onPositionField={vi.fn()} onToggleChief={vi.fn()}
    />,
  );
  return { onDeactivateUnit, onReactivateUnit };
}

afterEach(() => { cleanup(); confirmDialog.mockReset(); });

describe("Org unit: deactivate / reactivate", () => {
  it("offers Deactivate on an active unit and asks before doing it", async () => {
    confirmDialog.mockResolvedValue(true);
    const { onDeactivateUnit } = mount(unit());
    fireEvent.click(screen.getByRole("button", { name: /Deactivate unit/ }));
    await waitFor(() => expect(onDeactivateUnit).toHaveBeenCalledWith("u1"));
    expect(confirmDialog.mock.calls[0][0]).toContain("QA Demo Personas");
  });

  it("does nothing when the person cancels the confirmation", async () => {
    confirmDialog.mockResolvedValue(false);
    const { onDeactivateUnit } = mount(unit());
    fireEvent.click(screen.getByRole("button", { name: /Deactivate unit/ }));
    await waitFor(() => expect(confirmDialog).toHaveBeenCalled());
    expect(onDeactivateUnit).not.toHaveBeenCalled();
  });

  it("shows an Inactive badge and Reactivate (not Deactivate) on an inactive unit", () => {
    const { onReactivateUnit } = mount(unit({ is_active: false }));
    expect(screen.getByText("Inactive")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Deactivate unit/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Reactivate unit/ }));
    expect(onReactivateUnit).toHaveBeenCalledWith("u1");
  });

  it("hides both from someone who cannot edit", () => {
    mount(unit(), { canEdit: false });
    expect(screen.queryByRole("button", { name: /Deactivate unit|Reactivate unit/ })).toBeNull();
  });
});
