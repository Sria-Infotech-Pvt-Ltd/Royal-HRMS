// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: [{ id: "a3", name: "Job Template A3", band: "A3", is_active: true }] }) }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_match, key: string) => String(vars?.[key] ?? "")) }));

import NewPositionForm from "./NewPositionForm";

afterEach(() => { cleanup(); post.mockReset(); });

describe("Hire employee > new position", () => {
  it("creates the position with the grade of the job template, and hands it back", async () => {
    post.mockResolvedValue({ data: { data: { id: "p9" } } });
    const onCreated = vi.fn();
    render(<NewPositionForm orgUnitId="u1" unitName="Mobile" onCreated={onCreated} onCancel={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Create position" }));
    expect(screen.getByRole("alert").textContent).toContain("Position title is required.");
    fireEvent.change(screen.getByLabelText(/Position title/), { target: { value: " App Developer " } });
    fireEvent.click(screen.getByRole("button", { name: /None/ }));
    fireEvent.click(screen.getByText("Job Template A3"));
    expect(screen.getByLabelText<HTMLSelectElement>("Grade").value).toBe("A3");
    fireEvent.click(screen.getByRole("button", { name: "Create position" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith({ id: "p9" }));
    expect(post.mock.calls[0][1]).toEqual({ org_unit: "u1", title: "App Developer", job_template: "a3", grade: "A3", is_chief: false });
  });

  it("shows why the server refused it", async () => {
    post.mockRejectedValue({ message: "You do not have permission to create positions." });
    render(<NewPositionForm orgUnitId="u1" unitName="Mobile" onCreated={vi.fn()} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Position title/), { target: { value: "App Developer" } });
    fireEvent.click(screen.getByRole("button", { name: "Create position" }));
    expect(await screen.findByText("You do not have permission to create positions.")).toBeTruthy();
  });
});
