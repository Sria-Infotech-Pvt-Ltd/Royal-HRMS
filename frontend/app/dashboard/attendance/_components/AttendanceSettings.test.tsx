// @vitest-environment jsdom
// Settings -> Attendance Rules: the one "Save All" / "Discard Changes" bar sits under the companion section (the Face ID
// upgrades card) and covers it too.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const clientPut = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { put: (...args: unknown[]) => clientPut(...args), patch: vi.fn() } }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: null, loading: false, error: null, refetch: () => {} }) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: () => {} }) }));
vi.mock("./WeeklyOffPatternsCard", () => ({ default: () => null }));

import AttendanceSettings, { type CompanionSection } from "./AttendanceSettings";

const companionSave = vi.fn();
const companionDiscard = vi.fn();
const companion = (isBusy = false): CompanionSection => ({
  content: <div data-testid="companion">Face ID upgrades</div>, isBusy, save: companionSave, discard: companionDiscard,
});

beforeEach(() => {
  clientPut.mockReset().mockResolvedValue({ data: { message: "Settings saved." } });
  companionSave.mockReset().mockResolvedValue(true);
  companionDiscard.mockReset();
});
afterEach(cleanup);

describe("AttendanceSettings save bar", () => {
  it("shows the companion section above the save bar", () => {
    render(<AttendanceSettings companion={companion()} />);
    const section = screen.getByTestId("companion");
    const saveAll = screen.getByRole("button", { name: /Save All/ });
    expect(section.compareDocumentPosition(saveAll) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("Save All saves the attendance rules and then the companion section", async () => {
    render(<AttendanceSettings companion={companion()} />);
    fireEvent.click(screen.getByRole("button", { name: /Save All/ }));
    await vi.waitFor(() => expect(companionSave).toHaveBeenCalledTimes(1));
    expect(clientPut).toHaveBeenCalledTimes(1);
  });

  it("Discard Changes drops the companion's draft too", () => {
    render(<AttendanceSettings companion={companion()} />);
    fireEvent.click(screen.getByRole("button", { name: "Discard Changes" }));
    expect(companionDiscard).toHaveBeenCalledTimes(1);
  });

  it("blocks the bar while the companion is saving", () => {
    render(<AttendanceSettings companion={companion(true)} />);
    expect(screen.getByRole("button", { name: /Save All/ }).hasAttribute("disabled")).toBe(true);
  });
});
