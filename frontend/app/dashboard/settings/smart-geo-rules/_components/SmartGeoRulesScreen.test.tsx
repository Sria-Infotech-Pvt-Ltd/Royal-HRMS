// @vitest-environment jsdom
// Settings -> Smart Geo Rules: groups in order (Push reminders first), confirmation with old and new, only changed rules are sent,
// the server's message in the group, and the no-access notice.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoPushStatus, SmartGeoRule } from "@/types/smartGeoRules";

const fetchState = {
  rules: { data: null as { rules: SmartGeoRule[] } | null, loading: false, error: null as string | null, status: null as number | null, refetch: vi.fn() },
  push: { data: null as SmartGeoPushStatus | null, loading: false, error: null as string | null, status: null as number | null, refetch: vi.fn() },
};
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string) => (url.includes("/push/") ? fetchState.push : fetchState.rules) }));
const put = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { put: (...args: unknown[]) => put(...args) } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import SmartGeoRulesScreen from "./SmartGeoRulesScreen";

function rule(over: Partial<SmartGeoRule> & Pick<SmartGeoRule, "name" | "group" | "label">): SmartGeoRule {
  return { kind: "int", value: 5, default: 5, isChanged: false, min: 1, max: 20, choices: null, ...over };
}
const RULES: SmartGeoRule[] = [
  rule({ name: "max_batch_events", group: "Upload limits", label: "Events in one upload", value: 50, default: 50, min: 1, max: 200 }),
  rule({ name: "push_reminders_enabled", group: "Push reminders", label: "Send a server push", kind: "bool", value: false, default: false, min: null, max: null }),
  rule({ name: "push_max_per_day", group: "Push reminders", label: "Most pushes per employee per day", value: 3, default: 3, min: 1, max: 20 }),
  rule({ name: "push_title", group: "Push reminders", label: "Push title", kind: "text", value: "Face verification needed", default: "Face verification needed", min: 3, max: 60 }),
];

beforeEach(() => {
  Object.assign(fetchState.rules, { data: { rules: RULES }, loading: false, error: null, status: null });
  Object.assign(fetchState.push, { data: { configured: true, enabled: false } });
  put.mockReset();
});
afterEach(cleanup);

describe("SmartGeoRulesScreen", () => {
  it("shows the Push reminders group first, with the Firebase note and status", () => {
    render(<SmartGeoRulesScreen />);
    const headings = screen.getAllByRole("heading", { level: 2 }).map(node => node.textContent);
    expect(headings).toEqual(["Push reminders", "Upload limits"]);
    expect(screen.getByText(/Server push reminders also need Firebase/)).toBeTruthy();
    expect(screen.getByText("Firebase is set up on the server")).toBeTruthy();
    expect(screen.getByText("Reminders are switched off")).toBeTruthy();
    expect(screen.getAllByText("Default: 3").length).toBe(1);
  });

  it("lists old and new in a confirmation, and sends only the changed rules", async () => {
    put.mockResolvedValue({});
    render(<SmartGeoRulesScreen />);
    const group = within(screen.getByRole("region", { name: "Push reminders" }));
    fireEvent.change(group.getByLabelText("Most pushes per employee per day"), { target: { value: "5" } });
    expect(group.getByTestId("edited-push_max_per_day")).toBeTruthy();
    fireEvent.click(group.getByRole("button", { name: "Save changes" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("3 → 5")).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][1]).toEqual({ rules: { push_max_per_day: 5 } });
  });

  it("switches a rule on and resets a saved rule to its default (null)", async () => {
    put.mockResolvedValue({});
    Object.assign(fetchState.rules, { data: { rules: RULES.map(r => (r.name === "push_max_per_day" ? { ...r, value: 8, isChanged: true } : r)) } });
    render(<SmartGeoRulesScreen />);
    const group = within(screen.getByRole("region", { name: "Push reminders" }));
    fireEvent.click(group.getByRole("switch", { name: "Send a server push" }));
    fireEvent.click(group.getByRole("button", { name: "Reset to default" }));
    fireEvent.click(group.getByRole("button", { name: "Save changes" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("Switched off → Switched on")).toBeTruthy();
    expect(dialog.getByText("8 → 3")).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(put).toHaveBeenCalled());
    expect(put.mock.calls[0][1]).toEqual({ rules: { push_reminders_enabled: true, push_max_per_day: null } });
  });

  it("shows the server's message inside the group when a save is refused", async () => {
    put.mockRejectedValue({ message: "Push title must be 3 to 60 characters.", status: 400 });
    render(<SmartGeoRulesScreen />);
    const group = within(screen.getByRole("region", { name: "Push reminders" }));
    fireEvent.change(group.getByLabelText("Push title"), { target: { value: "ab" } });
    fireEvent.click(group.getByRole("button", { name: "Save changes" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Save changes" }));
    expect((await group.findByRole("alert")).textContent).toContain("Push title must be 3 to 60 characters.");
  });

  it("does not send a number box holding something that is not a whole number", () => {
    render(<SmartGeoRulesScreen />);
    const group = within(screen.getByRole("region", { name: "Upload limits" }));
    fireEvent.change(group.getByLabelText("Events in one upload"), { target: { value: "5.5" } });
    fireEvent.click(group.getByRole("button", { name: "Save changes" }));
    expect(group.getByRole("alert").textContent).toContain("Enter a whole number.");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("explains that only an all-branches manager can change rules when the server answers 403 on save", async () => {
    put.mockRejectedValue({ message: "Only an all-branches manager can change LIVE mode.", status: 403 });
    render(<SmartGeoRulesScreen />);
    const group = within(screen.getByRole("region", { name: "Upload limits" }));
    fireEvent.change(group.getByLabelText("Events in one upload"), { target: { value: "60" } });
    fireEvent.click(group.getByRole("button", { name: "Save changes" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Save changes" }));
    expect((await group.findByRole("alert")).textContent).toContain("Only an all-branches Smart Geo manager can change these rules.");
  });

  it("shows a no-access notice when the server refuses to show the rules", () => {
    Object.assign(fetchState.rules, { data: null, status: 403, error: "no" });
    render(<SmartGeoRulesScreen />);
    expect(screen.getByRole("alert").textContent).toContain("You do not have access to Smart Geo rules.");
  });
});
