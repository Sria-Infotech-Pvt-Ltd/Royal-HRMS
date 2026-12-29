// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { announceMasterDataCreated } from "@/lib/masterDataEvents";

const writes = vi.hoisted(() => ({ state: "settled" as "busy" | "settled" | "failed" }));
vi.mock("@/lib/masterDataWrites", () => ({ writeState: () => writes.state }));

import MasterDataReturnBar from "./MasterDataReturnBar";

const close = vi.fn();
const formTab = { closed: false };

function openFrom(search: string, opener: unknown = formTab) {
  window.history.replaceState(null, "", `/dashboard/branches${search}`);
  Object.defineProperty(window, "opener", { value: opener, configurable: true });
  return render(<MasterDataReturnBar />);
}
const save = (kind: Parameters<typeof announceMasterDataCreated>[0]) => act(() => announceMasterDataCreated(kind));
const pass = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

beforeEach(() => { vi.useFakeTimers(); vi.spyOn(window, "close").mockImplementation(close); close.mockReset(); writes.state = "settled"; formTab.closed = false; });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("the maintenance page opened with (+) Add", () => {
  it("shows nothing on a normal visit, on a copied link, or for an unknown kind", () => {
    expect(openFrom("").container.innerHTML).toBe("");
    cleanup();
    expect(openFrom("?masterData=branch", null).container.innerHTML).toBe("");
    cleanup();
    expect(openFrom("?masterData=nonsense").container.innerHTML).toBe("");
  });

  it("says what to add, then closes the tab once the record is saved and nothing is still saving", () => {
    openFrom("?masterData=branch");
    expect(screen.getByText("Add the new Company Code here. Your form is still open in the other tab.")).toBeTruthy();
    writes.state = "busy";
    save("branch");
    expect(screen.getByText("Saved. Taking you back to your form…")).toBeTruthy();
    pass(5000);
    expect(close).not.toHaveBeenCalled();
    writes.state = "settled";
    pass(300);
    expect(close).toHaveBeenCalledOnce();
  });

  it("does not leave for another kind of record", () => {
    openFrom("?masterData=branch");
    save("position");
    pass(5000);
    expect(close).not.toHaveBeenCalled();
  });

  it("stays when asked to, when a follow-up save failed, and when the form's tab is gone", () => {
    openFrom("?masterData=branch");
    save("branch");
    fireEvent.click(screen.getByRole("button", { name: "Stay here" }));
    pass(5000);
    expect(close).not.toHaveBeenCalled();
    cleanup();

    openFrom("?masterData=branch");
    writes.state = "failed";
    save("branch");
    pass(5000);
    expect(close).not.toHaveBeenCalled();
    cleanup();

    writes.state = "settled";
    openFrom("?masterData=branch");
    formTab.closed = true;
    save("branch");
    pass(5000);
    expect(close).not.toHaveBeenCalled();
  });

  it("does not close the tab on someone who goes on working in it", () => {
    openFrom("?masterData=orgUnit");
    save("orgUnit");
    fireEvent.pointerDown(document.body);
    expect(screen.getByText("Saved. It is now in the list on your form.")).toBeTruthy();
    pass(5000);
    expect(close).not.toHaveBeenCalled();
  });

  it("keeps the tab open where one save is only the first step, with a button to go back", () => {
    openFrom("?masterData=salaryStructure");
    save("salaryStructure");
    pass(5000);
    expect(close).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Back to your form" }));
    expect(close).toHaveBeenCalledOnce();
  });

  it("says how to go back when the browser does not allow the tab to be closed", () => {
    openFrom("?masterData=branch");
    fireEvent.click(screen.getByRole("button", { name: "Back to your form" }));
    pass(500);
    expect(screen.getByText("You can close this tab. Your form is still open in the other tab.")).toBeTruthy();
  });
});
