// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { useEffect, useRef } from "react"
import type { Announcement } from "@/types/announcement"

const { post, put } = vi.hoisted(() => ({ post: vi.fn(), put: vi.fn() }))
vi.mock("@/lib/clientApi", () => ({ default: { post, put } }))
vi.mock("@/components/SearchableSelect", () => ({ default: () => <div data-testid="searchable-select" /> }))
vi.mock("./AttachmentFields", () => ({ default: () => <div data-testid="attachment-fields" /> }))

import { useAnnouncementForm } from "@/hooks/useAnnouncementForm"
import AnnouncementFormModal from "./AnnouncementFormModal"

const onSaved = vi.fn()
const EMPTY_LIST = { refetch: vi.fn() }

function Harness({ edit }: { edit?: Announcement }) {
  const controller = useAnnouncementForm({ isOrgWide: true, myBranchId: null, onSaved })
  const { openCreate, openEdit } = controller
  const hasOpened = useRef(false)
  useEffect(() => {
    if (hasOpened.current) return
    hasOpened.current = true
    if (edit) openEdit(edit)
    else openCreate()
  }, [edit, openCreate, openEdit])
  return <AnnouncementFormModal controller={controller} orgUnits={[]} branches={[]} orgUnitList={EMPTY_LIST} branchList={EMPTY_LIST} isOrgWide canEmail />
}

function fillRequired() {
  fireEvent.change(screen.getByLabelText(/Title/), { target: { value: "Office closed Friday" } })
  fireEvent.change(screen.getByLabelText(/Body/), { target: { value: "Diwali holiday." } })
  fireEvent.change(screen.getByLabelText(/Category/), { target: { value: "holiday" } })
}

const PUBLISHED: Announcement = {
  id: 7, title: "Town hall", body: "Friday", category: "event", visibility: "all", target_org_unit: null, target_org_unit_name: "",
  target_branch: null, target_branch_name: "", is_pinned: false, send_email: false, notify_in_app: true, posted_by: "u1",
  posted_by_name: "Asha Rao", posted_by_role: "", views_count: 0, reactions_count: 0, has_reacted: false, can_edit: true,
  attachments: [], links: [], created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:00:00Z",
  status: "published", priority: "normal", publish_at: null, expires_at: null, published_at: "2026-12-01T09:00:00Z",
}

beforeEach(() => { post.mockReset(); put.mockReset(); onSaved.mockReset() })
afterEach(cleanup)

describe("AnnouncementFormModal", () => {
  it("offers Cancel, Save Draft and Publish for a new announcement, with email off and the in-app notification on", () => {
    render(<Harness />)
    expect(screen.getByRole("button", { name: /Cancel/ })).toBeTruthy()
    expect(screen.getByRole("button", { name: /Save Draft/ })).toBeTruthy()
    expect(screen.getByRole("button", { name: /^\s*Publish$/ })).toBeTruthy()
    expect((screen.getByLabelText(/Send email notification/) as HTMLInputElement).checked).toBe(false)
    expect((screen.getByLabelText(/Send in-app notification/) as HTMLInputElement).checked).toBe(true)
    expect(screen.getByLabelText(/Priority/)).toBeTruthy()
  })

  it("calls the main button Schedule once a future publish date is picked", () => {
    render(<Harness />)
    fireEvent.change(screen.getAllByPlaceholderText("DD-MM-YYYY")[0], { target: { value: "31122099" } })
    expect(screen.getByRole("button", { name: /Schedule/ })).toBeTruthy()
    expect(screen.queryByRole("button", { name: /^\s*Publish$/ })).toBeNull()
  })

  it("shows what is missing instead of sending an incomplete announcement", () => {
    render(<Harness />)
    fireEvent.click(screen.getByRole("button", { name: /Save Draft/ }))
    expect(screen.getByText("Title is required.")).toBeTruthy()
    expect(screen.getByText("Body is required.")).toBeTruthy()
    expect(post).not.toHaveBeenCalled()
  })

  it("sends one request however often Publish is pressed, disables the buttons meanwhile, then reports the result", async () => {
    let finish: (value: unknown) => void = () => {}
    post.mockReturnValue(new Promise(resolve => { finish = resolve }))
    render(<Harness />)
    fillRequired()
    fireEvent.click(screen.getByRole("button", { name: /^\s*Publish$/ }))
    fireEvent.click(screen.getByRole("button", { name: /Publishing/ }))
    expect(post).toHaveBeenCalledTimes(1)
    expect((screen.getByRole("button", { name: /Save Draft/ }) as HTMLButtonElement).disabled).toBe(true)
    const body = post.mock.calls[0][1] as FormData
    expect(body.get("action")).toBe("publish")
    expect(body.get("send_email")).toBe("false")
    await act(async () => {
      finish({ data: { data: { ...PUBLISHED, publish_result: { status: "published", changed: true, recipients: 42, notified: 42, publish_at: null, published_at: null } } } })
    })
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith("Published to 42 employees.", expect.anything()))
  })

  it("saves a draft with action=draft", async () => {
    post.mockResolvedValue({ data: { data: { ...PUBLISHED, status: "draft" } } })
    render(<Harness />)
    fillRequired()
    fireEvent.click(screen.getByRole("button", { name: /Save Draft/ }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith("Draft saved.", expect.anything()))
    expect((post.mock.calls[0][1] as FormData).get("action")).toBe("draft")
  })

  it("offers only Save Changes when editing an announcement that has already gone out", async () => {
    put.mockResolvedValue({ data: { data: PUBLISHED } })
    render(<Harness edit={PUBLISHED} />)
    expect(screen.queryByRole("button", { name: /Save Draft/ })).toBeNull()
    expect(screen.queryByRole("button", { name: /Publish|Schedule/ })).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/ }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith("Changes saved.", expect.anything()))
    expect((put.mock.calls[0][1] as FormData).get("action")).toBeNull()
  })

  it("shows the server's message when saving fails, and keeps the form open", async () => {
    post.mockRejectedValue({ message: "The expiry must be after the publish date and time.", data: { expires_at: ["The expiry must be after the publish date and time."] } })
    render(<Harness />)
    fillRequired()
    fireEvent.click(screen.getByRole("button", { name: /Save Draft/ }))
    await waitFor(() => expect(screen.getAllByText("The expiry must be after the publish date and time.").length).toBeGreaterThan(0))
    expect(onSaved).not.toHaveBeenCalled()
    expect(screen.getByRole("button", { name: /Save Draft/ })).toBeTruthy()
  })
})
