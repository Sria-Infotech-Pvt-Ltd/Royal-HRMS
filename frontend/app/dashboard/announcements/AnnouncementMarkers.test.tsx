// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import type { Announcement } from "@/types/announcement"
import AnnouncementCard from "./AnnouncementCard"
import AnnouncementMarkers from "./AnnouncementMarkers"

afterEach(cleanup)

const BASE: Announcement = {
  id: 9, title: "Diwali bonus", body: "Credited with November salary.", category: "payroll", visibility: "all",
  target_org_unit: null, target_org_unit_name: "", target_branch: null, target_branch_name: "", is_pinned: false, send_email: false,
  posted_by: "u1", posted_by_name: "Asha Rao", posted_by_role: "HR", views_count: 3, reactions_count: 0, has_reacted: false,
  can_edit: false, attachments: [], links: [], created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:00:00Z",
  status: "published", priority: "normal", published_at: "2026-12-01T09:00:00Z", is_read: true,
}

function card(overrides: Partial<Announcement>) {
  render(<AnnouncementCard ann={{ ...BASE, ...overrides }} onOpen={vi.fn()} onEdit={vi.fn()} onArchive={vi.fn()} onToggleReact={vi.fn()} />)
}

describe("announcement markers", () => {
  it("marks an unread announcement on its card", () => {
    card({ is_read: false })
    expect(screen.getByTestId("unread-marker").textContent).toContain("Unread")
  })

  it("shows no marker once it has been read, or when the server says nothing about read state", () => {
    card({ is_read: true })
    expect(screen.queryByTestId("unread-marker")).toBeNull()
    cleanup()
    card({ is_read: undefined })
    expect(screen.queryByTestId("unread-marker")).toBeNull()
  })

  it("shows Important and Urgent priorities, and nothing for Normal", () => {
    render(<AnnouncementMarkers priority="urgent" />)
    expect(screen.getByText("Urgent").className).toBe("chip crit")
    cleanup()
    render(<AnnouncementMarkers priority="important" />)
    expect(screen.getByText("Important").className).toBe("chip warn")
    cleanup()
    const { container } = render(<AnnouncementMarkers priority="normal" />)
    expect(container.textContent).toBe("")
  })

  it("offers Archive rather than Delete on a published card the viewer may change", () => {
    card({ can_edit: true })
    expect(screen.getByRole("button", { name: "Archive" })).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull()
  })
})
