// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FaceAnomaly } from "@/types/faceRegistration";

const state = { anomalies: [] as FaceAnomaly[], total: 0, isLoading: false, error: null as string | null };
vi.mock("@/hooks/useFaceAnomalies", () => ({ useFaceAnomalies: () => state }));

import FaceAnomaliesCard from "./FaceAnomaliesCard";

const ROW: FaceAnomaly = {
  employee_uuid: "u1", employee_id: "09000057", employee_name: "Test Person", branch: "HQ",
  flags: { repeated_refusals: 6, location_jump: 1 },
};

beforeEach(() => { state.anomalies = []; state.total = 0; state.error = null; });
afterEach(cleanup);

describe("FaceAnomaliesCard", () => {
  it("says when nothing is unusual", () => {
    render(<FaceAnomaliesCard onSelect={vi.fn()} />);
    expect(screen.getByText("Nothing unusual in the last 7 days.")).toBeTruthy();
  });

  it("lists each flag in words and opens the person on click", () => {
    state.anomalies = [ROW];
    state.total = 1;
    const onSelect = vi.fn();
    render(<FaceAnomaliesCard onSelect={onSelect} />);
    expect(screen.getByText("Refused 6 times")).toBeTruthy();
    expect(screen.getByText("1 impossible location jump(s)")).toBeTruthy();
    fireEvent.click(screen.getByText("Test Person"));
    expect(onSelect).toHaveBeenCalledWith(ROW);
  });

  it("points to the full report when there are more than shown", () => {
    state.anomalies = [ROW];
    state.total = 30;
    render(<FaceAnomaliesCard onSelect={vi.fn()} />);
    expect(screen.getByText(/Showing 1 of 30/)).toBeTruthy();
  });
});
