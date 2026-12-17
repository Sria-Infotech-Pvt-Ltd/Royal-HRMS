// @vitest-environment jsdom
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useEmailShellPreview } from "./useEmailShellPreview";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));

beforeEach(() => { post.mockReset(); });
afterEach(cleanup);

describe("useEmailShellPreview", () => {
  it("shows nothing for an empty body and does not call the server", () => {
    const { result } = renderHook(() => useEmailShellPreview("", null));
    expect(result.current).toBe("");
    expect(post).not.toHaveBeenCalled();
  });

  it("starts with the on-screen look, then switches to the server's mail in the saved design", async () => {
    post.mockResolvedValue({ data: { data: { html: "<html>SERVER DESIGN</html>" } } });
    const { result } = renderHook(() => useEmailShellPreview("<p>Hello</p>", null));
    expect(result.current).toContain("<p>Hello</p>");
    await waitFor(() => expect(result.current).toBe("<html>SERVER DESIGN</html>"));
  });

  it("keeps the on-screen look when the server cannot answer", async () => {
    post.mockImplementation(async () => { throw new Error("down"); });
    const { result } = renderHook(() => useEmailShellPreview("<p>Hello</p>", null));
    await waitFor(() => expect(post).toHaveBeenCalled());
    await new Promise(resolve => setTimeout(resolve, 50)); // let the failed call settle before the test ends
    expect(result.current).toContain("<p>Hello</p>");
  });
});
