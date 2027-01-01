// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

const lookup = vi.hoisted(() => vi.fn());
vi.mock("@/hooks/useIfscLookup", () => ({ useIfscLookup: () => ({ lookup }) }));
import IfscInput from "./IfscInput";

afterEach(() => { cleanup(); lookup.mockReset(); });

function Form() {
  const [value, setValue] = useState("");
  return <IfscInput value={value} onChange={setValue} />;
}
const type = (value: string) => fireEvent.change(screen.getByRole("textbox"), { target: { value } });

describe("IfscInput", () => {
  it("names the bank and branch once the code is complete", async () => {
    lookup.mockResolvedValue({ bank: "Sample Bank", branch: "Kondapur", address: "", city: "Hyderabad", state: "" });
    render(<Form />);
    type("sbin000");
    expect(lookup).not.toHaveBeenCalled();
    type("sbin0001234");
    expect(await screen.findByText("Sample Bank · Kondapur · Hyderabad")).toBeTruthy();
    expect(lookup).toHaveBeenCalledWith("SBIN0001234");
  });

  it("warns about an unknown code and forgets the warning when it is changed", async () => {
    lookup.mockResolvedValue(null);
    render(<Form />);
    type("SBIN0009999");
    expect(await screen.findByText(/No bank was found for this code/)).toBeTruthy();
    type("SBIN000999");
    expect(screen.getByRole("status").textContent).toBe("");
  });

  it("ignores the answer for a code that was changed meanwhile", async () => {
    let answerFirst: (bank: unknown) => void = () => undefined;
    lookup.mockReturnValueOnce(new Promise(resolve => { answerFirst = resolve; })).mockResolvedValueOnce(null);
    render(<Form />);
    type("SBIN0001111");
    type("SBIN0002222");
    await act(async () => answerFirst({ bank: "First Bank", branch: "", city: "" }));
    expect(screen.queryByText("First Bank")).toBeNull();
  });
});
