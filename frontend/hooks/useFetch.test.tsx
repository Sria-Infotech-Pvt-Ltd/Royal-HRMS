// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { announceMasterDataCreated } from "@/lib/masterDataEvents";
import { REQUESTS_UPDATED_EVENT, useFetch } from "./useFetch";

const get = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { get: (...args: unknown[]) => get(...args) } }));

interface Pending { resolve: (value: unknown) => void; reject: (reason: unknown) => void }
let pending: Pending[] = [];

function respond(index: number, data: unknown) {
  pending[index].resolve({ data: { data } });
}

beforeEach(() => {
  pending = [];
  get.mockReset().mockImplementation(() => new Promise((resolve, reject) => { pending.push({ resolve, reject }); }));
});
afterEach(() => cleanup());

describe("useFetch: identical requests in flight are shared", () => {
  it("makes one request for the same URL asked for at the same moment, and gives every caller the answer", async () => {
    const first = renderHook(() => useFetch<string>("/attendance/today/"));
    const second = renderHook(() => useFetch<string>("/attendance/today/"));
    const third = renderHook(() => useFetch<string>("/attendance/today/"));
    expect(get).toHaveBeenCalledTimes(1);
    await act(async () => { respond(0, "figures"); });
    await waitFor(() => expect(third.result.current.data).toBe("figures"));
    expect(first.result.current.data).toBe("figures");
    expect(second.result.current.data).toBe("figures");
  });

  it("keeps different URLs, and the signed-in-user variant of a URL, apart", () => {
    renderHook(() => useFetch<string>("/a/"));
    renderHook(() => useFetch<string>("/b/"));
    renderHook(() => useFetch<string>("/a/", { asSignedInUser: true }));
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("asks again once the first request has finished, so nothing stale is served", async () => {
    const first = renderHook(() => useFetch<string>("/attendance/today/"));
    await act(async () => { respond(0, "morning"); });
    await waitFor(() => expect(first.result.current.data).toBe("morning"));
    const later = renderHook(() => useFetch<string>("/attendance/today/"));
    expect(get).toHaveBeenCalledTimes(2);
    await act(async () => { respond(1, "afternoon"); });
    await waitFor(() => expect(later.result.current.data).toBe("afternoon"));
  });

  it("makes its own request on refetch, even while another is in flight, so it cannot get an answer from before the change", async () => {
    const view = renderHook(() => useFetch<string>("/attendance/today/"));
    expect(get).toHaveBeenCalledTimes(1);
    act(() => { view.result.current.refetch(); });
    expect(get).toHaveBeenCalledTimes(2);
    await act(async () => { respond(1, "after the punch"); });
    await waitFor(() => expect(view.result.current.data).toBe("after the punch"));
  });

  it("gives every caller the failure when the shared request fails, and allows a retry afterwards", async () => {
    const first = renderHook(() => useFetch<string>("/attendance/today/"));
    const second = renderHook(() => useFetch<string>("/attendance/today/"));
    await act(async () => { pending[0].reject({ response: { data: { message: "Server error" } }, status: 500 }); });
    await waitFor(() => expect(second.result.current.error).toBe("Server error"));
    expect(first.result.current.error).toBe("Server error");
    renderHook(() => useFetch<string>("/attendance/today/"));
    expect(get).toHaveBeenCalledTimes(2);
  });
});

describe("useFetch: refreshOnReturn keeps a list current while the page stays open", () => {
  let visibility: "visible" | "hidden" = "visible";
  beforeEach(() => {
    visibility = "visible";
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
  });

  let counter = 0;   // a fresh URL per test: an unanswered request from the previous test must not be joined
  async function loaded(options?: { refreshOnReturn: boolean }) {
    pending = [];
    const url = `/my/corrections-${counter += 1}/`;
    const view = renderHook(() => useFetch<string>(url, options));
    await act(async () => { respond(0, "pending"); });
    await waitFor(() => expect(view.result.current.data).toBe("pending"));
    return view;
  }

  it("fetches again, quietly, when the tab comes back, and shows the new status without a loading flash", async () => {
    const view = await loaded({ refreshOnReturn: true });
    await act(async () => { window.dispatchEvent(new Event("focus")); });
    expect(get).toHaveBeenCalledTimes(2);
    expect(view.result.current.loading).toBe(false);
    expect(view.result.current.data).toBe("pending");          // old rows stay until the answer arrives
    await act(async () => { respond(1, "approved"); });
    await waitFor(() => expect(view.result.current.data).toBe("approved"));
  });

  it("fetches again when a notification announces a change", async () => {
    await loaded({ refreshOnReturn: true });
    await act(async () => { window.dispatchEvent(new CustomEvent(REQUESTS_UPDATED_EVENT)); });
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("a failed quiet refresh leaves the rows and shows no error", async () => {
    const view = await loaded({ refreshOnReturn: true });
    await act(async () => { window.dispatchEvent(new Event("focus")); });
    await act(async () => { pending[1].reject({ response: { data: { message: "boom" } } }); });
    expect(view.result.current.data).toBe("pending");
    expect(view.result.current.error).toBeNull();
  });

  it("does nothing while the tab is hidden, and does nothing unless asked", async () => {
    await loaded({ refreshOnReturn: true });
    visibility = "hidden";
    await act(async () => { window.dispatchEvent(new Event("focus")); });
    expect(get).toHaveBeenCalledTimes(1);
    cleanup();
    get.mockClear();
    visibility = "visible";
    await loaded();
    await act(async () => { window.dispatchEvent(new Event("focus")); window.dispatchEvent(new CustomEvent(REQUESTS_UPDATED_EVENT)); });
    expect(get).toHaveBeenCalledTimes(1);
  });
});

describe("useFetch: a list that got a new master record", () => {
  it("refetchQuietly keeps what is on screen until the new answer is there, and a failure changes nothing", async () => {
    const view = renderHook(() => useFetch<string[]>("/branches/"));
    await act(async () => { respond(0, ["Hyderabad"]); });
    act(() => { view.result.current.refetchQuietly(); });
    expect(view.result.current.loading).toBe(false);
    expect(view.result.current.data).toEqual(["Hyderabad"]);
    await act(async () => { respond(1, ["Hyderabad", "Pune"]); });
    expect(view.result.current.data).toEqual(["Hyderabad", "Pune"]);

    act(() => { view.result.current.refetchQuietly(); });
    await act(async () => { pending[2].reject(new Error("offline")); });
    expect(view.result.current.data).toEqual(["Hyderabad", "Pune"]);
    expect(view.result.current.error).toBeNull();
  });

  it("does not hand out a kept list from before the record was added", async () => {
    const first = renderHook(() => useFetch<string[]>("/branches/kept/", { cache: true }));
    await act(async () => { respond(0, []); });
    first.unmount();
    renderHook(() => useFetch<string[]>("/branches/kept/", { cache: true })).unmount();
    expect(get).toHaveBeenCalledTimes(1);
    announceMasterDataCreated("branch");
    renderHook(() => useFetch<string[]>("/branches/kept/", { cache: true }));
    expect(get).toHaveBeenCalledTimes(2);
  });
});
