// @vitest-environment jsdom
// The request form: what is filled in and locked, what must be entered, and the order in which it is saved (draft, files, submission).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import { EMPLOYEE, SAMPLE_OPTIONS, sampleForm, sampleRequest } from "./fixtures";
import type { PositionChangeFormData } from "@/types/positionChange";

const server = vi.hoisted(() => ({ form: null as unknown, post: vi.fn(), confirm: vi.fn(), showToast: vi.fn() }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({ data: url?.includes("/options/") ? SAMPLE_OPTIONS : url ? server.form : null, loading: false, error: null, refetch: vi.fn() }),
}));
vi.mock("@/lib/clientApi", () => ({ default: { post: server.post, delete: vi.fn() } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: server.showToast }) }));
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => server.confirm }));
vi.mock("@/components/SearchableSelect", () => ({
  default: ({ value, options, onChange, placeholder, disabled }: { value: string; options: { value: string; label: string }[]; onChange: (value: string) => void; placeholder: string; disabled?: boolean }) => (
    <select aria-label={placeholder} value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
      <option value="">-</option>
      {options.filter(option => option.value).map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select>
  ),
}));
vi.mock("@/components/shared/DateInput", () => ({
  default: ({ id, value, onChange }: { id: string; value: string; onChange: (iso: string) => void }) => <input id={id} value={value} onChange={event => onChange(event.target.value)} />,
}));

import PositionChangeFormModal from "./PositionChangeFormModal";

function mount(over: Partial<PositionChangeFormData> = {}) {
  server.form = sampleForm(over);
  const onClose = vi.fn();
  const onSaved = vi.fn();
  render(<PositionChangeFormModal employeeCode={EMPLOYEE.employee_id} onClose={onClose} onSaved={onSaved} />);
  return { onClose, onSaved };
}

const type = (label: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
function fillIn() {
  type(/^Change type/, "promotion");
  type(/^Effective date/, "2026-12-28");
  type("Select a vacant position", "seat-1");
  type(/^Reason for change/, "Ready for more responsibility");
}

beforeEach(() => {
  server.post.mockReset().mockImplementation((url: string) => Promise.resolve({ data: { data: url.endsWith("/documents/") ? { id: "file-1", file_name: "letter.pdf", file_size: 10 } : { id: "request-1" } } }));
  server.confirm.mockReset().mockResolvedValue(true);
  server.showToast.mockReset();
});
afterEach(cleanup);

describe("Position change form", () => {
  it("fills in the employee's details and locks them", () => {
    mount();
    for (const [label, value] of [["Employee name", EMPLOYEE.name], ["Employee ID", EMPLOYEE.employee_id], ["Department", "Delivery"], ["Current position", "Software Engineer"], ["Reporting manager", "Asha Manager"]]) {
      const field = screen.getByLabelText<HTMLInputElement>(label);
      expect(field.value).toBe(value);
      expect(field.readOnly).toBe(true);
    }
  });

  it("asks for every mandatory field and sends nothing until they are filled in", async () => {
    mount();
    press("Submit Request");
    for (const message of ["Choose the new position.", "Choose the change type.", "Enter the effective date.", "Enter the reason for the change."]) {
      expect(await screen.findByText(message)).toBeTruthy();
    }
    expect(server.post).not.toHaveBeenCalled();
  });

  it("saves the request and then submits it", async () => {
    const { onClose, onSaved } = mount();
    fillIn();
    press("Submit Request");
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(server.post.mock.calls.map(([url]) => url)).toEqual([API.positionChanges.list, API.positionChanges.submit("request-1")]);
    expect(server.post.mock.calls[0][1]).toMatchObject({ employee: EMPLOYEE.employee_id, new_position: "seat-1", new_org_unit: "unit-1", change_type: "promotion", effective_date: "2026-12-28" });
    expect(onSaved).toHaveBeenCalled();
    expect(server.showToast).toHaveBeenCalledWith("Request submitted. HR has been notified.", "success");
  });

  it("saves an unfinished request as a draft without submitting it", async () => {
    const { onClose } = mount();
    type(/^Reason for change/, "Not finished yet");
    press("Save as Draft");
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(server.post.mock.calls.map(([url]) => url)).toEqual([API.positionChanges.list]);
  });

  it("stays open with the server's reason when the request is refused", async () => {
    server.post.mockImplementation((url: string) => url === API.positionChanges.list
      ? Promise.resolve({ data: { data: { id: "request-1" } } })
      : Promise.reject({ response: { status: 409, data: { success: false, message: "This position is no longer vacant.", data: null } } }));
    const { onClose } = mount();
    fillIn();
    press("Submit Request");
    expect((await screen.findByRole("alert")).textContent).toContain("This position is no longer vacant.");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("opens the saved draft", () => {
    mount({ draft: sampleRequest({ status: "draft", request_number: null, reason: "Written yesterday", effective_date: "2026-12-30" }) });
    expect(screen.getByLabelText<HTMLTextAreaElement>(/^Reason for change/).value).toBe("Written yesterday");
    expect(screen.getByText("You are editing your saved draft.")).toBeTruthy();
  });

  it("cannot be used while another request is open", () => {
    mount({ open_request: { id: "request-9", request_number: "PCR-2026-0009", status: "pending_hr", status_display: "Pending HR Approval", is_scheduled: false, effective_date: "2026-12-28", new_position: "Lead" } });
    expect(screen.getByText(/PCR-2026-0009 is waiting for HR approval/)).toBeTruthy();
    for (const name of ["Submit Request", "Save as Draft"]) expect(screen.getByRole<HTMLButtonElement>("button", { name }).disabled).toBe(true);
  });

  it("asks an administrator why they raise it, and only them", async () => {
    mount({ is_admin_override: true });
    fillIn();
    press("Submit Request");
    expect(await screen.findByText("Say why this is raised by an administrator.")).toBeTruthy();
    expect(server.post).not.toHaveBeenCalled();
  });

  it("asks before typed text is thrown away", async () => {
    server.confirm.mockResolvedValue(false);
    const { onClose } = mount();
    type(/^Reason for change/, "Something");
    press("Cancel");
    await waitFor(() => expect(server.confirm).toHaveBeenCalled());
    expect(onClose).not.toHaveBeenCalled();
  });

  it("lets a superuser change the position directly: one button, no draft, no HR", async () => {
    const { onSaved, onClose } = mount({ is_direct: true });
    server.post.mockImplementation((url: string) => Promise.resolve({ data: { data: sampleRequest(url === API.positionChanges.list ? { status: "draft" } : { status: "approved" }) } }));
    expect(screen.queryByRole("button", { name: "Save as Draft" })).toBeNull();
    expect(screen.getByText("The position changes on the effective date, without an approval.")).toBeTruthy();
    fillIn();
    press("Change position");
    await waitFor(() => expect(server.showToast).toHaveBeenCalledWith("The position was changed.", "success"));
    expect(server.post.mock.calls.map(([url]) => url)).toEqual([API.positionChanges.list, API.positionChanges.submit("request-1")]);
    expect(onSaved).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("says that a superuser's change for a later date is scheduled", async () => {
    mount({ is_direct: true });
    server.post.mockResolvedValue({ data: { data: sampleRequest({ status: "approved", is_scheduled: true }) } });
    fillIn();
    press("Change position");
    await waitFor(() => expect(server.showToast).toHaveBeenCalledWith("The position change is scheduled.", "success"));
  });
});
