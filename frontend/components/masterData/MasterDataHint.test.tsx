// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { announceMasterDataCreated } from "@/lib/masterDataEvents";

const user = vi.hoisted(() => ({ current: null as { permissions?: string[]; is_superuser?: boolean } | null }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => user.current }));

import SearchableSelect from "@/components/SearchableSelect";
import MasterDataHint from "./MasterDataHint";

const refetch = vi.fn();
const refetchQuietly = vi.fn();
const list = (over: { loading?: boolean; error?: string | null } = {}) => ({ refetch, refetchQuietly, ...over });
const addLink = () => screen.queryByRole("link", { name: /Add Company Code/ });

beforeEach(() => { user.current = { is_superuser: true }; refetch.mockReset(); refetchQuietly.mockReset(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("MasterDataHint", () => {
  it("stays out of the way while there are records, or while they are still loading", () => {
    const { container, rerender } = render(<MasterDataHint kind="branch" count={3} list={list()} />);
    expect(container.innerHTML).toBe("");
    rerender(<MasterDataHint kind="branch" count={0} list={list({ loading: true })} />);
    expect(container.innerHTML).toBe("");
  });

  it("says there is no data and links to the page that maintains it, in a new tab", () => {
    render(<MasterDataHint kind="branch" count={0} list={list()} />);
    expect(screen.getByText("No data available")).toBeTruthy();
    expect(addLink()?.getAttribute("href")).toBe("/dashboard/branches?masterData=branch");
    expect(addLink()?.getAttribute("target")).toBe("_blank");
  });

  it("opens the page by script, so that tab may close itself after saving; a blocked pop-up falls back to the link", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(window);
    render(<MasterDataHint kind="branch" count={0} list={list()} />);
    const link = addLink();
    if (!link) throw new Error("no link");
    expect(fireEvent.click(link)).toBe(false);
    expect(open).toHaveBeenCalledExactlyOnceWith("/dashboard/branches?masterData=branch", "_blank");
    open.mockReturnValue(null);
    expect(fireEvent.click(link)).toBe(true);
  });

  it("tells someone who may not add one whom to ask, without a link that leads nowhere", () => {
    user.current = { permissions: ["branches.view"] };
    render(<MasterDataHint kind="branch" count={0} list={list()} />);
    expect(screen.getByText("No data available. Ask your administrator to add it.")).toBeTruthy();
    expect(addLink()).toBeNull();
  });

  it("shows a failed load as a failure, with a way to try again, and never as an empty list", () => {
    render(<MasterDataHint kind="branch" count={0} list={list({ error: "Request failed." })} />);
    expect(screen.queryByText("No data available")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("reloads the list quietly when a record of its own kind is saved, even while it has records", () => {
    render(<MasterDataHint kind="branch" count={2} list={list()} />);
    act(() => announceMasterDataCreated("position"));
    expect(refetchQuietly).not.toHaveBeenCalled();
    act(() => announceMasterDataCreated("branch"));
    expect(refetchQuietly).toHaveBeenCalledOnce();
    expect(refetch).not.toHaveBeenCalled();
  });

  it("looks again when the person comes back to the tab, but only while there is nothing to choose", () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    const { rerender } = render(<MasterDataHint kind="branch" count={0} list={list()} />);
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(refetchQuietly).toHaveBeenCalledOnce();
    rerender(<MasterDataHint kind="branch" count={1} list={list()} />);
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(refetchQuietly).toHaveBeenCalledOnce();
  });

  it("uses a button where the record is added on the same page", () => {
    const onAdd = vi.fn();
    user.current = null;
    render(<MasterDataHint kind="ratingScale" count={0} list={list()} onAdd={onAdd} />);
    fireEvent.click(screen.getByRole("button", { name: /Add Rating scale/ }));
    expect(onAdd).toHaveBeenCalledOnce();
  });
});

describe("SearchableSelect with master data", () => {
  const select = (options: { value: string; label: string }[], hasMaster = true) =>
    render(<SearchableSelect value="" onChange={vi.fn()} options={options} placeholder="Pick one" master={hasMaster ? { kind: "branch", list: list() } : undefined} />);
  const openWith = (search: string) => {
    fireEvent.click(screen.getByRole("button", { name: /Pick one/ }));
    fireEvent.change(screen.getByPlaceholderText("Search…"), { target: { value: search } });
  };

  it("shows the hint under the field when there is nothing to choose; a 'None' option is not a record", () => {
    select([{ value: "", label: "None" }]);
    expect(addLink()).toBeTruthy();
  });

  it("offers Add after a search that finds nothing", () => {
    select([{ value: "1", label: "Hyderabad" }]);
    expect(addLink()).toBeNull();
    openWith("Pune");
    expect(screen.getByText("No matches.")).toBeTruthy();
    expect(addLink()).toBeTruthy();
  });

  it("is unchanged for a fixed list", () => {
    select([], false);
    openWith("Pune");
    expect(screen.getByText("No matches.")).toBeTruthy();
    expect(addLink()).toBeNull();
  });
});
