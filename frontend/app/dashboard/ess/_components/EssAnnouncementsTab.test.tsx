// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import type { Announcement, PageMeta } from "@/types/announcement"

const { post, fetchedUrls, page } = vi.hoisted(() => ({
  post: vi.fn(),
  fetchedUrls: [] as string[],
  page: { current: null as PageMeta | null },
}))
vi.mock("@/lib/clientApi", () => ({ default: { post } }))
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ userId: "reader-1" }) }))
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    if (url) fetchedUrls.push(url)
    const isList = Boolean(url && url.startsWith("/announcements/?"))
    return { data: isList ? page.current : null, loading: false, error: null, status: null, refetch: vi.fn() }
  },
}))

import { NOTIFICATIONS_CHANGED_EVENT } from "@/lib/notificationEvents"
import EssAnnouncementsTab from "./EssAnnouncementsTab"

function announcement(id: number, title: string, overrides: Partial<Announcement> = {}): Announcement {
  return {
    id, title, body: `${title} body`, category: "general", visibility: "all", target_org_unit: null, target_org_unit_name: "",
    target_branch: null, target_branch_name: "", is_pinned: false, send_email: false, posted_by: "hr-1", posted_by_name: "Asha Rao",
    posted_by_role: "HR", views_count: 0, reactions_count: 0, has_reacted: false, can_edit: false, attachments: [], links: [],
    created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:00:00Z", status: "published", priority: "normal",
    published_at: "2026-12-01T09:00:00Z", is_read: true, ...overrides,
  }
}

beforeEach(() => {
  fetchedUrls.length = 0
  post.mockReset()
  post.mockResolvedValue({ data: { data: {} } })
  localStorage.clear()
  page.current = {
    count: 2, filtered_count: 2, page: 1, page_size: 10, total_pages: 1, pinned_count: 0, unread_count: 1, total_reactions: 0, total_views: 0,
    results: [announcement(1, "Holiday on Monday", { is_read: false, priority: "urgent" }), announcement(2, "Canteen menu")],
  }
})
afterEach(cleanup)

describe("EssAnnouncementsTab", () => {
  it("marks unread announcements and their priority on the cards", () => {
    render(<EssAnnouncementsTab />)
    expect(screen.getAllByTestId("unread-marker")).toHaveLength(1)
    expect(screen.getByText("Urgent", { selector: ".chip" }).className).toBe("chip crit")     // not the "Urgent" category pill
  })

  it("filters to unread announcements and shows how many there are", () => {
    render(<EssAnnouncementsTab />)
    const unread = screen.getByRole("button", { name: /Unread \(1\)/ })
    fireEvent.click(unread)
    expect(fetchedUrls.at(-1)).toContain("unread=1")
    expect(unread.getAttribute("aria-pressed")).toBe("true")
  })

  it("marks an unread announcement read when it is opened, refreshes the bell and shows its attachments", async () => {
    page.current = {
      ...(page.current as PageMeta),
      results: [announcement(1, "Holiday on Monday", {
        is_read: false,
        links: [{ title: "Holiday list", url: "https://intranet.example.com/holidays" }],
      })],
    }
    const bell = vi.fn()
    window.addEventListener(NOTIFICATIONS_CHANGED_EVENT, bell)
    render(<EssAnnouncementsTab />)
    fireEvent.click(screen.getByText("Holiday on Monday"))
    await waitFor(() => expect(post).toHaveBeenCalledWith("/announcements/1/read/"))
    await waitFor(() => expect(bell).toHaveBeenCalled())
    expect(screen.getByRole("link", { name: /Holiday list/ })).toBeTruthy()
    await waitFor(() => expect(screen.queryAllByTestId("unread-marker")).toHaveLength(0))
    window.removeEventListener(NOTIFICATIONS_CHANGED_EVENT, bell)
  })

  it("does not mark an already read announcement again", async () => {
    render(<EssAnnouncementsTab />)
    fireEvent.click(screen.getByText("Canteen menu"))
    await waitFor(() => expect(post).toHaveBeenCalledWith("/announcements/2/view/"))
    expect(post).not.toHaveBeenCalledWith("/announcements/2/read/")
  })
})
