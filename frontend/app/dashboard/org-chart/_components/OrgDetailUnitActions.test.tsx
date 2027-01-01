// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { OrgUnit, Position } from "@/types/orgStructure";

const confirmDialog = vi.fn();
vi.mock("@/components/DialogProvider", () => ({ confirmDialog: (message: string) => confirmDialog(message) }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_m, key: string) => vars?.[key] ?? "") }));

import OrgDetail from "./OrgDetail";

const unit = (over: Partial<OrgUnit> = {}): OrgUnit => ({
  id: "u1", name: "QA Demo Personas", code: "", parent: null, cost_center: "", is_active: true, is_department_level: false,
  position_count: 0, child_count: 0, created_at: "", updated_at: "", ...over,
});

function mount(orgUnit: OrgUnit, extra: { canEdit?: boolean; positions?: Position[]; selected?: { type: "unit" | "position"; id: string } } = {}) {
  const onDeactivateUnit = vi.fn();
  const onReactivateUnit = vi.fn();
  render(
    <OrgDetail
      selected={extra.selected ?? { type: "unit", id: orgUnit.id }} units={[orgUnit]} positions={extra.positions ?? []} jobs={[]} branches={[]} canEdit={extra.canEdit ?? true} isSuperuser={false}
      placementHistory={[]} placementHistoryLoading={false} onSelect={vi.fn()} onAddSubUnit={vi.fn()} onDeleteUnit={vi.fn()}
      onDeactivateUnit={onDeactivateUnit} onReactivateUnit={onReactivateUnit} onAddPosition={vi.fn()} onAssign={vi.fn()} onVacate={vi.fn()}
      onDeactivate={vi.fn()} canManagePermissions={false} onPermissions={vi.fn()} onReactivate={vi.fn()} canDelete onDelete={vi.fn()}
      onCancelScheduled={vi.fn()} onUnitField={vi.fn()} onPositionField={vi.fn()} onToggleChief={vi.fn()}
      branchList={{ refetch: vi.fn() }}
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

const position = (over: Partial<Position> = {}): Position => ({
  id: "p1", org_unit: "u1", org_unit_name: "QA Demo Personas", job_template: null, job_template_name: null, title: "Analyst", grade: "L3", is_chief: false, is_active: true,
  holder: null, holder_name: null, holder_employee_id: null, holder_since: null, scheduled: null, branch: null, branch_name: null, reports_to: null,
  created_at: "", updated_at: "", ...over,
});

describe("Positions: nobody is moved from the org chart", () => {
  const held = position({ holder: "person-1", holder_name: "Asha Holder", holder_since: "2026-01-01" });

  it("has no skills on a position", () => {
    mount(unit(), { positions: [position()], selected: { type: "position", id: "p1" } });
    expect(screen.getByText("Placement history")).toBeTruthy();
    expect(screen.queryByText(/skills/i)).toBeNull();
  });

  it("offers Assign on a vacant position only", () => {
    mount(unit(), { positions: [held, position({ id: "p2", title: "Vacant Analyst" })] });
    expect(screen.getAllByRole("button", { name: "Assign" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /Reassign|Move employees/ })).toBeNull();
  });

  it("shows a position kept for a disabled account as vacant, says why it cannot be given away, and locks it", () => {
    const kept = position({ is_seat_kept: true, is_chief: true });
    mount(unit(), { positions: [kept], selected: { type: "position", id: "p1" } });
    expect(screen.getByText("Vacant")).toBeTruthy();
    expect(screen.getByText(/kept for an employee whose account is disabled/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /assign/i })).toBeNull();
    expect((screen.getByDisplayValue("Analyst") as HTMLInputElement).disabled).toBe(true); // the query returns the title input
    expect((screen.getByRole("button", { name: /Deactivate/ }) as HTMLButtonElement).disabled).toBe(true); // role button is a <button> here
    cleanup();
    mount(unit(), { positions: [kept] });   // the same seat as head of its unit and in the unit's list
    expect(screen.queryByRole("button", { name: /assign/i })).toBeNull();
  });

  it("has no Reassign on a position somebody holds", () => {
    mount(unit(), { positions: [held], selected: { type: "position", id: "p1" } });
    expect(screen.getAllByText("Asha Holder").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /assign/i })).toBeNull();
  });

  it("locks the title and Deactivate of a filled position, and leaves both open on a vacant one", () => {
    mount(unit(), { positions: [held], selected: { type: "position", id: "p1" } });
    expect((screen.getByDisplayValue("Analyst") as HTMLInputElement).disabled).toBe(true); // the query returns the title input
    expect((screen.getByRole("button", { name: /Deactivate/ }) as HTMLButtonElement).disabled).toBe(true); // role button is a <button> here
    expect(screen.getByText(/This position is filled/)).toBeTruthy();
    cleanup();
    mount(unit(), { positions: [position()], selected: { type: "position", id: "p1" } });
    expect((screen.getByDisplayValue("Analyst") as HTMLInputElement).disabled).toBe(false); // the query returns the title input
    expect((screen.getByRole("button", { name: /Deactivate/ }) as HTMLButtonElement).disabled).toBe(false); // role button is a <button> here
    expect(screen.queryByText(/This position is filled/)).toBeNull();
  });
});
