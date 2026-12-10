// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FaceTemplate } from "@/types/faceRegistration";

const deactivate = vi.fn();
const state = {
  templates: [] as FaceTemplate[], total: 0, isLoading: false, error: null as string | null,
  actionError: null as string | null, savingId: null as string | null, deactivate,
};
vi.mock("@/hooks/useFaceTemplates", () => ({ useFaceTemplates: () => state }));

import FaceReferencesPanel from "./FaceReferencesPanel";

const ACTIVE: FaceTemplate = {
  id: "t1", source: "auto_punch", model_version: "face-api.js-faceRecognitionNet-v1", anchor_distance: 0.31,
  is_active: true, created_at: "2026-12-01T09:00:00Z", last_matched_at: null, deactivated_at: null,
  deactivated_by_name: "", deactivation_reason: "",
};

beforeEach(() => {
  deactivate.mockReset().mockResolvedValue(true);
  state.templates = [];
  state.error = null;
});
afterEach(cleanup);

describe("FaceReferencesPanel", () => {
  it("says when there are no extra references", () => {
    render(<FaceReferencesPanel employeeUuid="e1" />);
    expect(screen.getByText("No extra references yet.")).toBeTruthy();
  });

  it("lists a reference and switches it off only with a reason", async () => {
    state.templates = [ACTIVE];
    render(<FaceReferencesPanel employeeUuid="e1" />);
    expect(screen.getByText("Learned from a confident punch")).toBeTruthy();
    fireEvent.click(screen.getByText("Switch off"));
    const confirm = screen.getByText("Confirm").closest("button") as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);                         // no reason yet
    fireEvent.change(screen.getByLabelText("Reason for switching the reference off"), { target: { value: "Different person" } });
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    expect(deactivate).toHaveBeenCalledWith(ACTIVE, "Different person");
  });

  it("shows who switched a reference off, and why", () => {
    state.templates = [{ ...ACTIVE, is_active: false, deactivated_by_name: "Face HR", deactivation_reason: "Blurry" }];
    render(<FaceReferencesPanel employeeUuid="e1" />);
    expect(screen.getByText("Switched off")).toBeTruthy();
    expect(screen.getByText(/Face HR: Blurry/)).toBeTruthy();
    expect(screen.queryByText("Switch off")).toBeNull();
  });
});
