// @vitest-environment jsdom
// The divider between two panels: dragging, its limits, the keyboard, remembering the width, and leaving the panels' contents alone.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ResizableSplit from "./ResizableSplit";

const KEY = "test_split_width";
const window_ = { resize: (_width: number) => undefined as void };
const drawn = vi.fn();
function Tree() { drawn(); return <p>tree</p>; }

beforeEach(() => {
  localStorage.clear();
  drawn.mockClear();
  document.documentElement.style.direction = "";
  Element.prototype.setPointerCapture = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: (entries: Array<{ contentRect: { width: number } }>) => void) { window_.resize = width => act(() => callback([{ contentRect: { width } }])); }
    observe() { return undefined; }
    disconnect() { return undefined; }
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function show(isSplit = true, containerWidth = 1200) {
  const view = render(
    <ResizableSplit isSplit={isSplit} handleLabel="Resize" storageKey={KEY} defaultWidth={360} minWidth={300} minRightWidth={420}><Tree /><p>details</p></ResizableSplit>,
  );
  window_.resize(containerWidth);
  return view;
}
const divider = () => screen.getByRole("separator", { name: "Resize" });
const width = () => Number(divider().getAttribute("aria-valuenow"));
const columns = () => divider().parentElement?.style.gridTemplateColumns;
function drag(from: number, ...to: number[]) {
  fireEvent.pointerDown(divider(), { button: 0, clientX: from });
  to.forEach(clientX => fireEvent.pointerMove(divider(), { clientX }));
  fireEvent.pointerUp(divider());
}

describe("ResizableSplit", () => {
  it("starts at the default width and the right panel takes the rest", () => {
    show();
    expect(columns()).toBe("360px minmax(0, 1fr)");
  });

  it("follows the pointer both ways, without drawing the panels again", () => {
    show();
    const before = drawn.mock.calls.length;
    drag(370, 400, 520);
    expect(columns()).toBe("510px minmax(0, 1fr)");
    drag(520, 480);
    expect(width()).toBe(470);
    expect(drawn.mock.calls.length).toBe(before);
  });

  it("stops when the pointer is released", () => {
    show();
    drag(370, 400);
    fireEvent.pointerMove(divider(), { clientX: 700 });
    expect(width()).toBe(390);
  });

  it("never gets too narrow and always leaves room for the right panel", () => {
    show();
    drag(370, -500);
    expect(width()).toBe(300);
    drag(300, 5000);
    expect(width()).toBe(1200 - 16 - 420);
  });

  it("moves the other way in a right-to-left language", () => {
    document.documentElement.style.direction = "rtl";
    show();
    drag(800, 700);
    expect(width()).toBe(460);
  });

  it("works from the keyboard, and a double-click expands and resets", () => {
    show();
    const press = (key: string) => { fireEvent.keyDown(divider(), { key }); return width(); };
    expect([press("ArrowRight"), press("ArrowLeft"), press("Home"), press("End"), press("Enter"), press("Enter")]).toEqual([384, 360, 300, 764, 360, 764]);
    fireEvent.doubleClick(divider());
    expect(width()).toBe(360);
  });

  it("remembers the width, and a smaller window only shows it narrower for a while", () => {
    show();
    drag(370, 570);
    cleanup();
    show();
    expect(width()).toBe(560);
    window_.resize(800);
    expect(width()).toBe(364);
    window_.resize(1200);
    expect(width()).toBe(560);
  });

  it("ignores a stored value that is not a width", () => {
    localStorage.setItem(KEY, "wide");
    show();
    expect(width()).toBe(360);
  });

  it("has no divider when only one panel is shown", () => {
    show(false);
    expect(screen.queryByRole("separator")).toBeNull();
    expect(screen.getByText("tree").parentElement?.style.gridTemplateColumns).toBe("minmax(0, 1fr)");
  });
});
