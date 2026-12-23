// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const mock = vi.hoisted(() => ({ catalog: null as unknown, loading: false, error: null as string | null }));
const patch = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/clientApi", () => ({ default: { patch } }));
vi.mock("@/lib/api/endpoints", () => ({ API: { notifications: { settingsCatalog: "/notifications/settings/catalog/" } } }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: mock.catalog, loading: mock.loading, error: mock.error, refetch: vi.fn() }) }));

import NotificationsConfigPage from "./page";

const SW = (key: string, label: string, extra: Record<string, unknown> = {}) =>
  ({ key, label, description: `${label} text`, icon: "ti-bell", value: false, canEdit: true, ...extra });

function catalogWith(groups: unknown[]) { mock.catalog = { groups }; }
const toggles = () => screen.getAllByRole("switch");
const openTiming = () => fireEvent.click(screen.getByRole("button", { name: /Timing/ }));

beforeEach(() => {
  mock.loading = false; mock.error = null; patch.mockReset();
  catalogWith([
    { name: "Group A", switches: [SW("a1", "Alpha"), SW("a2", "Beta", { canEdit: false })] },
    { name: "Group B", switches: [SW("b1", "Gamma", { confirmOn: "Sends a push to everyone", options: [{ key: "n", label: "Delay", kind: "int", value: 5, default: 3, min: 1, max: 9, unit: "min", canEdit: true }] })] },
  ]);
});
afterEach(cleanup);

describe("Notification settings page", () => {
  it("draws groups and switches only from the catalog", () => {
    render(<NotificationsConfigPage />);
    expect(screen.getByText("Group A")).toBeTruthy();
    expect(screen.getByText("Group B")).toBeTruthy();
    expect(screen.getByText("Alpha")).toBeTruthy();
    expect(screen.getByText("0 on")).toBeTruthy();
    expect(screen.getByText("3 off")).toBeTruthy();
  });
  it("shows a skeleton while loading and a retry card on error", () => {
    mock.loading = true; mock.catalog = null;
    const { unmount } = render(<NotificationsConfigPage />);
    expect(screen.getByRole("status", { name: /Loading notification settings/ })).toBeTruthy();
    unmount();
    mock.loading = false; mock.error = "Boom";
    render(<NotificationsConfigPage />);
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });
  it("shows a locked note and disables the switch it cannot change", () => {
    render(<NotificationsConfigPage />);
    expect((toggles()[1] as HTMLButtonElement).disabled).toBe(true);
    expect((toggles()[1] as HTMLButtonElement).getAttribute("aria-checked")).toBe("false");
  });
  it("shows the Firebase state as a chip without any path", () => {
    catalogWith([{ name: "G", switches: [SW("f", "Fire", { status: { kind: "firebase", configured: false, message: "Server push needs Firebase set up on the server" } })] }]);
    render(<NotificationsConfigPage />);
    expect(screen.getByText("Server push needs Firebase set up on the server")).toBeTruthy();
  });
  it("shows nothing static when the catalog is empty", () => {
    catalogWith([]);
    render(<NotificationsConfigPage />);
    expect(screen.queryByText("Leave Notifications")).toBeNull();
    expect(screen.queryByText("Group A")).toBeNull();
    expect(screen.getByText("No notification settings are available.")).toBeTruthy();
  });
  it("locks a switch the caller cannot edit and says why", () => {
    render(<NotificationsConfigPage />);
    expect(screen.getByText(/do not have permission to change this setting/)).toBeTruthy();
    fireEvent.click(toggles()[1]);
    expect(patch).not.toHaveBeenCalled();
  });
  it("saves a plain switch with the catalog endpoint", async () => {
    patch.mockResolvedValue({ data: { data: { groups: [{ name: "Group A", switches: [SW("a1", "Alpha", { value: true })] }] } } });
    render(<NotificationsConfigPage />);
    fireEvent.click(toggles()[0]);
    await waitFor(() => expect(patch).toHaveBeenCalledWith("/notifications/settings/catalog/", { changes: [{ key: "a1", value: true }] }));
  });
  it("asks for confirmation before turning on a switch that needs it", async () => {
    patch.mockResolvedValue({ data: { data: { groups: [] } } });
    render(<NotificationsConfigPage />);
    fireEvent.click(toggles()[2]);
    expect(patch).not.toHaveBeenCalled();
    expect(screen.getByText("Sends a push to everyone")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Turn on" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("/notifications/settings/catalog/", { changes: [{ key: "b1", value: true }] }));
  });
  it("puts the switch back and says so when saving fails", async () => {
    patch.mockRejectedValue({ message: "Nope" });
    render(<NotificationsConfigPage />);
    fireEvent.click(toggles()[0]);
    await waitFor(() => expect(screen.getByText("Nope")).toBeTruthy());
    expect(toggles()[0].getAttribute("aria-checked")).toBe("false");
  });
  it("saves an option inside its range only", async () => {
    patch.mockResolvedValue({ data: { data: { groups: [] } } });
    render(<NotificationsConfigPage />);
    expect(screen.queryByLabelText("Delay")).toBeNull();
    openTiming();
    const input = screen.getByLabelText("Delay");
    expect(screen.getByText("Allowed 1 to 9. Default 3.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reset to default" })).toBeTruthy();
    expect(screen.queryByTitle("Edited")).toBeNull();
    fireEvent.change(input, { target: { value: "50" } });
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.change(input, { target: { value: "7" } });
    expect(screen.getByTitle("Edited")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("/notifications/settings/catalog/", { options: [{ switch: "b1", key: "n", value: 7 }] }));
  });
});
