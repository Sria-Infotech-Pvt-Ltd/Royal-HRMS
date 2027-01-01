// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/clientApi", () => ({ default: { post: vi.fn() } }));

import ResignationRequestModal from "./ResignationRequestModal";

afterEach(cleanup);

describe("the notice of a resignation", () => {
  it("comes from the employment terms and cannot be changed by the employee", () => {
    render(<ResignationRequestModal noticePeriodDays={30} onClose={vi.fn()} onSubmitted={vi.fn()} />);
    const notice = screen.getByDisplayValue(/30/) as HTMLInputElement;
    expect(notice.readOnly || notice.disabled).toBe(true);
    fireEvent.click(screen.getAllByRole("button").at(-1)!);
    expect(screen.getByText("Please select your proposed last day.")).toBeTruthy();
  });
});
