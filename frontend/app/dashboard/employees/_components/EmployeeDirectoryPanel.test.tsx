// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { DirectoryCatalogue, DirectoryConfig, DirectoryField, SavedDirectoryView } from "@/types/employeeDirectory";

// The real panel, hooks, dialogs and table; only the network, permissions, routing, toasts and the row's own dialogs are stubs.
type Body = Record<string, unknown>;
const get = vi.fn<(url: string) => Promise<unknown>>();
const post = vi.fn<(url: string, body: Body) => Promise<unknown>>();
const patch = vi.fn<(url: string, body: Body) => Promise<unknown>>();
const remove = vi.fn<(url: string) => Promise<unknown>>();
vi.mock("@/lib/clientApi", () => ({ default: {
  get: (url: string) => get(url), post: (url: string, body: Body) => post(url, body), patch: (url: string, body: Body) => patch(url, body), delete: (url: string) => remove(url),
} }));
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ is_superuser: true, branch: "" }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => false }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/dashboard/employees" }));
const showToast = vi.fn();
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/components/DialogProvider", () => ({ promptDialog: () => Promise.resolve("Email List"), confirmDialog: () => Promise.resolve(true) }));
vi.mock("@/components/employees/JoiningDateAlert", () => ({ default: () => null }));
vi.mock("./Avatar", () => ({ default: () => null }));
vi.mock("./EmployeeRowActionsMenu", () => ({ default: () => null }));
vi.mock("./PerformActionModal", () => ({ default: () => null }));
vi.mock("./OnboardingHistoryModal", () => ({ default: () => null }));

import { useDirectoryLayout } from "@/hooks/useDirectoryLayout";
import { useDirectoryViews } from "@/hooks/useDirectoryViews";
import { useEmployees } from "@/hooks/useEmployees";
import { toolbarFilters } from "@/lib/employeeDirectoryToolbar";
import EmployeeDirectoryPanel from "./EmployeeDirectoryPanel";

const field = (key: string, label: string, over: Partial<DirectoryField> = {}): DirectoryField => ({
  key, label, kind: "text", operators: ["contains", "not_contains", "equals", "is_empty", "is_not_empty"], options: [], is_sortable: true, is_sensitive: false, is_masked: false, ...over,
});
const CATALOGUE: DirectoryCatalogue = {
  categories: [
    { key: "basic", label: "Basic", fields: [field("full_name", "Full Name"), field("employee_id", "Employee ID")] },
    { key: "job", label: "Job", fields: [field("designation", "Position"), field("branch", "Location", { kind: "choice", operators: ["is", "is_not"], options: [{ value: "Pune", label: "Pune" }, { value: "", label: "Not set" }] })] },
    { key: "contact", label: "Contact", fields: [field("work_email", "Official Email")] },
    { key: "statutory", label: "Statutory", fields: [field("pan_number", "PAN", { kind: "presence", operators: ["is_empty", "is_not_empty"], is_sortable: false, is_sensitive: true, is_masked: true })] },
  ],
  default_columns: ["designation", "branch"], pinned: ["full_name", "employee_id"], max_columns: 60,
};
const STATS = { total: 2, active: 2, probation: 0, onboarding: 0, notice_period: 0, exited: 0, departments: 0, branch_names: ["Pune"], department_names: [], new_this_month: 0, needs_reporting_manager: 0 };
const person = (id: string, email: string) => ({
  id, uuid: `uuid-${id}`, employee_id: id, first_name: "Asha", last_name: id, full_name: `Asha ${id}`, email, phone: "", department: "", designation: "Developer", branch: "Pune",
  date_of_joining: "2024-04-01", is_active: true, status: "active", reporting_manager: null, values: { work_email: email, pan_number: "••••234F" },
});
const EMAIL_VIEW: SavedDirectoryView = {
  id: "v1", name: "Missing emails", is_default: true, has_removed_parts: false,
  config: { columns: ["work_email"], filters: [{ field: "work_email", op: "is_empty", value: null }], sort: { field: "full_name", direction: "desc" }, toolbar: { status: "active" } },
};
let views: SavedDirectoryView[];

beforeEach(() => {
  views = [];
  get.mockImplementation(url => Promise.resolve({ data: { data: url === API.employees.directory.fields ? CATALOGUE : url === API.employees.directory.views ? views : STATS } }));
  post.mockImplementation((url, body) => Promise.resolve({ data: { data: url === API.employees.directory.list
    ? { results: [person("E1", "asha@example.com"), person("E2", "bala@example.com")], count: 2, page: 1, total_pages: 1 }
    : { id: "v9", name: body.name, is_default: false, has_removed_parts: false, config: body.config } } }));
  patch.mockResolvedValue({ data: { data: null } });
  remove.mockResolvedValue({ data: {} });
});
afterEach(() => { cleanup(); for (const mock of [get, post, patch, remove, showToast]) mock.mockReset(); });

function Harness() {
  const layout = useDirectoryLayout();
  const list = useEmployees(layout);
  const state = useDirectoryViews({ layout, toolbar: list.toolbar, onApplyToolbar: toolbar => list.applyToolbar(toolbarFilters(toolbar)) });
  return <EmployeeDirectoryPanel list={list} layout={layout} views={state} canEdit={false} canEditOnboarding={false} onOpen={vi.fn()} />;
}

const listCalls = () => post.mock.calls.filter(([url]) => url === API.employees.directory.list);
const lastList = () => listCalls().at(-1)?.[1] as (DirectoryConfig & { page: number }) | undefined;
const press = (name: string | RegExp, within_: ReturnType<typeof within> = within(document.body)) => fireEvent.click(within_.getByRole("button", { name }));
const dialog = () => within(screen.getByRole("dialog"));
async function open() {
  render(<Harness />);
  await screen.findByText("Asha E1");
}

describe("Employee Directory > how many are listed", () => {
  it("counts disabled accounts and people who left in the total too, because the table lists them", async () => {
    const standard = get.getMockImplementation();
    get.mockImplementation(url => (url === API.employees.stats ? Promise.resolve({ data: { data: { ...STATS, total: 19, disabled: 1, exited: 2 } } }) : standard?.(url) ?? Promise.reject(new Error("unexpected"))));
    await open();
    expect(await screen.findByText("2 of 22")).toBeTruthy();
  });
});

describe("Employee Directory > Columns", () => {
  it("adds Official Email and shows it for every listed employee; the name always stays", async () => {
    await open();
    expect(screen.queryByText("asha@example.com")).toBeNull();
    press("Columns");
    expect(dialog().queryByRole("checkbox", { name: "Full Name" })).toBeNull();       // fixed, so it is not offered
    fireEvent.change(dialog().getByRole("searchbox"), { target: { value: "official" } });
    fireEvent.click(dialog().getByRole("checkbox", { name: "Official Email" }));
    press("Apply", dialog());
    expect(await screen.findByText("asha@example.com")).toBeTruthy();
    expect(screen.getByText("bala@example.com")).toBeTruthy();
    expect(screen.getByText("Asha E1")).toBeTruthy();
    expect(lastList()?.columns.at(-1)).toBe("work_email");
  });

  it("reorders, hides and resets the columns before applying them", async () => {
    await open();
    press("Columns");
    press("Reset to default", dialog());
    const order = () => dialog().getAllByRole("listitem").slice(1).map(item => item.querySelector("span")?.textContent);
    expect(order()).toEqual(["Position", "Location"]);
    press("Move Location up", dialog());
    expect(order()).toEqual(["Location", "Position"]);
    const [, first, second] = dialog().getAllByRole("listitem");
    const dataTransfer = { setData: vi.fn() };
    fireEvent.dragStart(first, { dataTransfer });
    fireEvent.dragOver(second, { dataTransfer });
    expect(order()).toEqual(["Position", "Location"]);
    press("Hide Position", dialog());
    const before = listCalls().length;
    press("Apply", dialog());
    await waitFor(() => expect(listCalls().length).toBe(before + 1));
    expect(lastList()?.columns).toEqual(["branch"]);
  });

  it("sorts by a heading on the server, and forgets the sort when its column is hidden", async () => {
    await open();
    press("Position");
    await waitFor(() => expect(lastList()?.sort).toEqual({ field: "designation", direction: "asc" }));
    press(/Position/, within(await screen.findByText("Asha E1").then(() => document.querySelector<HTMLElement>(".tbl-h") ?? document.body)));
    await waitFor(() => expect(lastList()?.sort).toEqual({ field: "designation", direction: "desc" }));
    await screen.findByText("Asha E1");
    press("Columns");
    press("Hide Position", dialog());
    press("Apply", dialog());
    await waitFor(() => expect(lastList()?.sort).toBeNull());
  });
});

describe("Employee Directory > Add filter", () => {
  async function addEmptyEmailFilter() {
    press("Add filter");
    press("Select", dialog());
    fireEvent.click(await screen.findByText("Official Email · Contact"));
    fireEvent.change(dialog().getByRole("combobox", { name: "Condition" }), { target: { value: "is_empty" } });
    press("Apply", dialog());
  }

  it('filters "Official Email is empty", shows it as a chip, and removes it again', async () => {
    await open();
    await addEmptyEmailFilter();
    await waitFor(() => expect(lastList()?.filters).toEqual([{ field: "work_email", op: "is_empty", value: null }]));
    expect(screen.getByTitle("Edit").textContent?.trim()).toBe("Official Email is empty");
    press("Remove Official Email");
    await waitFor(() => expect(lastList()?.filters).toEqual([]));
    expect(screen.queryByTitle("Edit")).toBeNull();
  });

  it("offers only operators that suit the field, and needs a value", async () => {
    await open();
    press("Add filter");
    press("Select", dialog());
    fireEvent.click(await screen.findByText("Location · Job"));
    expect(dialog().getAllByRole("option").map(option => option.textContent)).toEqual(["is", "is not"]);
    const apply = dialog().getByRole("button", { name: "Apply" }) as HTMLButtonElement;
    expect(apply.disabled).toBe(true);
    fireEvent.click(dialog().getByRole("checkbox", { name: "Pune" }));
    fireEvent.click(dialog().getByRole("checkbox", { name: "Not set" }));
    fireEvent.click(apply);
    await waitFor(() => expect(lastList()?.filters).toEqual([{ field: "branch", op: "is", value: ["Pune", ""] }]));
    fireEvent.click(screen.getByTitle("Edit"));
    expect((dialog().getByRole("checkbox", { name: "Pune" }) as HTMLInputElement).checked).toBe(true);
  });

  it("Clear all removes the added filters and the toolbar's", async () => {
    await open();
    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), { target: { value: "active" } });
    await waitFor(() => expect(lastList()?.toolbar).toEqual({ status: "active" }));
    await addEmptyEmailFilter();
    press("Clear all");
    await waitFor(() => expect(lastList()).toMatchObject({ filters: [], toolbar: {} }));
  });
});

describe("Employee Directory > Views", () => {
  it("opens with the default view, asking for the list once", async () => {
    views = [EMAIL_VIEW];
    await open();
    expect(listCalls()).toHaveLength(1);
    expect(lastList()).toEqual({ ...EMAIL_VIEW.config, page: 1 });
    expect(screen.getByRole("button", { name: /Missing emails/ })).toBeTruthy();
    expect((screen.getByRole("combobox", { name: "Status" }) as HTMLSelectElement).value).toBe("active");
  });

  it("goes back to the standard table, and says when a view was changed", async () => {
    views = [EMAIL_VIEW];
    await open();
    press("Remove Official Email");
    expect(await screen.findByText("(changed)")).toBeTruthy();
    press(/Missing emails/);
    press("Standard view", dialog());
    await waitFor(() => expect(lastList()).toMatchObject({ filters: [], sort: null, toolbar: {} }));
    expect(lastList()?.columns).toContain("date_of_joining");
  });

  it("saves the table as a named view, and can rename, set as default and delete one", async () => {
    views = [{ ...EMAIL_VIEW, is_default: false }];
    await open();
    press("Views");
    press("Save as new view", dialog());
    await waitFor(() => expect(post).toHaveBeenCalledWith(API.employees.directory.views, expect.objectContaining({ name: "Email List" })));
    press("Views");
    press("Open the directory with Missing emails", dialog());
    await waitFor(() => expect(patch).toHaveBeenCalledWith(API.employees.directory.view("v1"), { is_default: true }));
    await waitFor(() => expect((dialog().getByRole("button", { name: "Rename Missing emails" }) as HTMLButtonElement).disabled).toBe(false));
    press("Rename Missing emails", dialog());
    await waitFor(() => expect(patch).toHaveBeenCalledWith(API.employees.directory.view("v1"), { name: "Email List" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    press("Views");
    await waitFor(() => expect((dialog().getByRole("button", { name: "Delete Missing emails" }) as HTMLButtonElement).disabled).toBe(false));
    press("Delete Missing emails", dialog());
    await waitFor(() => expect(remove).toHaveBeenCalledWith(API.employees.directory.view("v1")));
  });

  it("still lists employees when the views cannot be loaded, and warns when a view lost a field", async () => {
    const standard = get.getMockImplementation();
    get.mockImplementation(url => (url === API.employees.directory.views ? Promise.reject(new Error("down")) : standard?.(url) ?? Promise.reject(new Error("unexpected"))));
    await open();
    cleanup();
    if (standard) get.mockImplementation(standard);
    views = [{ ...EMAIL_VIEW, has_removed_parts: true }];
    await open();
    expect(screen.getByText(/fields you can no longer see/)).toBeTruthy();
  });
});
