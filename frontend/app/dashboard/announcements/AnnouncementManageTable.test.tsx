// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import type { ManagePage, ManageRow } from "@/types/announcement"
import AnnouncementManageTable from "./AnnouncementManageTable"

afterEach(cleanup)

function row(overrides: Partial<ManageRow>): ManageRow {
  return {
    id: 1, title: "Town hall", category: "event", priority: "normal", status: "published", visibility: "all",
    audience_label: "All Employees", target_org_unit: null, target_branch: null, is_pinned: false, posted_by_name: "Asha Rao",
    published_by_name: "Asha Rao", publish_at: null, published_at: "2026-12-01T09:00:00Z", expires_at: null, archived_at: null,
    created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-01T08:00:00Z", recipients: 40, read: 30, unread: 10,
    can_edit: true, can_publish: false, can_archive: true, can_delete: false, ...overrides,
  }
}

const PAGE: ManagePage = {
  count: 3, page: 1, page_size: 20, total_pages: 1,
  status_counts: { all: 3, draft: 1, scheduled: 0, published: 1, expired: 1, archived: 0 },
  results: [
    row({ id: 1 }),
    row({ id: 2, title: "Leave policy draft", category: "policy", priority: "urgent", status: "draft", published_by_name: "",
      published_at: null, recipients: 0, read: 0, unread: 0, can_publish: true, can_archive: false, can_delete: true }),
    row({ id: 3, title: "Old notice", status: "expired", visibility: "branch", audience_label: "Hyderabad" }),
  ],
}

function setup(overrides: Partial<React.ComponentProps<typeof AnnouncementManageTable>> = {}) {
  const handlers = { onStatus: vi.fn(), onPage: vi.fn(), onEdit: vi.fn(), onPublish: vi.fn(), onArchive: vi.fn(), onDelete: vi.fn() }
  render(<AnnouncementManageTable data={PAGE} loading={false} error={null} status="" busyId={null} {...handlers} {...overrides} />)
  return handlers
}

function rowOf(title: string): HTMLElement {
  const cell = screen.getByText(title)
  const tableRow = cell.closest("tr")
  if (!tableRow) throw new Error(`no row for ${title}`)
  return tableRow
}

describe("AnnouncementManageTable", () => {
  it("shows every column, with status and priority chips in their colours", () => {
    setup()
    for (const heading of ["Title", "Category", "Priority", "Audience", "Published by", "Published date", "Status", "Recipients", "Read", "Unread"]) {
      expect(screen.getByRole("columnheader", { name: heading })).toBeTruthy()
    }
    expect(within(rowOf("Town hall")).getByText("Published").className).toBe("chip ok")
    expect(within(rowOf("Leave policy draft")).getByText("Draft").className).toBe("chip brand")
    expect(within(rowOf("Old notice")).getByText("Expired").className).toBe("chip warn")
    expect(within(rowOf("Leave policy draft")).getByText("Urgent").className).toBe("chip crit")
    expect(within(rowOf("Old notice")).getByText("Hyderabad")).toBeTruthy()
    const counts = within(rowOf("Town hall")).getAllByRole("cell").slice(7, 10).map(cell => cell.textContent)
    expect(counts).toEqual(["40", "30", "10"])
  })

  it("offers only the actions each row allows", () => {
    setup()
    const published = within(rowOf("Town hall"))
    expect(published.getByRole("button", { name: /Archive/ })).toBeTruthy()
    expect(published.queryByRole("button", { name: /Delete/ })).toBeNull()
    expect(published.queryByRole("button", { name: /Publish/ })).toBeNull()
    const draft = within(rowOf("Leave policy draft"))
    expect(draft.getByRole("button", { name: /Publish/ })).toBeTruthy()
    expect(draft.getByRole("button", { name: /Delete/ })).toBeTruthy()
    expect(draft.queryByRole("button", { name: /Archive/ })).toBeNull()
  })

  it("asks before deleting a draft, then deletes it", () => {
    const handlers = setup()
    fireEvent.click(within(rowOf("Leave policy draft")).getByRole("button", { name: /Delete/ }))
    expect(screen.getByText(/will be deleted permanently/)).toBeTruthy()
    expect(handlers.onDelete).not.toHaveBeenCalled()
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }))
    expect(handlers.onDelete).toHaveBeenCalledWith(expect.objectContaining({ id: 2 }))
  })

  it("publishes a draft straight away and filters by status with counts", () => {
    const handlers = setup()
    fireEvent.click(within(rowOf("Leave policy draft")).getByRole("button", { name: /Publish/ }))
    expect(handlers.onPublish).toHaveBeenCalledWith(expect.objectContaining({ id: 2 }))
    fireEvent.click(screen.getByRole("button", { name: "Draft (1)" }))
    expect(handlers.onStatus).toHaveBeenCalledWith("draft")
  })

  it("shows a working indicator instead of the buttons on the row being changed", () => {
    setup({ busyId: 2 })
    expect(within(rowOf("Leave policy draft")).queryByRole("button")).toBeNull()
    expect((within(rowOf("Town hall")).getByRole("button", { name: /Archive/ }) as HTMLButtonElement).disabled).toBe(true)
  })
})
