import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

// Server-render (no DOM) like the other component tests; useFetch is mocked per URL.
const fetched: Record<string, unknown> = {};
let loading = false;
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    const key = url ? Object.keys(fetched).find(k => url.startsWith(k)) : undefined;
    return { data: key ? fetched[key] : null, loading, error: null, status: null, refetch: () => {} };
  },
}));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: () => {} }) }));
vi.mock("@/lib/clientApi", () => ({ default: { post: vi.fn(), get: vi.fn() } }));

import AnnouncementCard from "./AnnouncementCard";
import EmpUpdatesCard from "./employee/EmpUpdatesCard";

const BANNER = "/dashboard/announcement/";
const post = {
  id: 5, title: "Diwali Celebration", body: "Lights and sweets", category: "event", visibility: "all",
  is_pinned: false, posted_by: "HR Team", created_at: "2026-11-01T10:00:00Z",
};

beforeEach(() => {
  for (const k of Object.keys(fetched)) delete fetched[k];
  loading = false;
});

describe("AnnouncementCard (HR / Manager / Admin dashboards)", () => {
  it("shows the post with a close (×) button", () => {
    fetched[BANNER] = post;
    const html = renderToStaticMarkup(<AnnouncementCard />);
    expect(html).toContain("Diwali Celebration");
    expect(html).toContain('aria-label="Close announcement"');
  });

  it("renders nothing (no empty box) when there is no eligible post", () => {
    fetched[BANNER] = {};                                  // API returns {} for "none"
    expect(renderToStaticMarkup(<AnnouncementCard />)).toBe("");
    expect(renderToStaticMarkup(<AnnouncementCard />)).not.toContain("No announcements");
  });

  it("keeps the loading state inside the card", () => {
    loading = true;
    expect(renderToStaticMarkup(<AnnouncementCard />)).toContain("Loading");
  });
});

describe("EmpUpdatesCard (Employee dashboard)", () => {
  it("shows the post with a dismiss button", () => {
    fetched[BANNER] = post;
    const html = renderToStaticMarkup(<EmpUpdatesCard />);
    expect(html).toContain("Diwali Celebration");
    expect(html).toContain('aria-label="Dismiss announcement"');
  });

  it("renders nothing when there is no post and no birthdays", () => {
    fetched[BANNER] = {};
    expect(renderToStaticMarkup(<EmpUpdatesCard />)).toBe("");
  });
});
