// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import ScrollableSelect, { type ScrollableSelectOption } from "./ScrollableSelect";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const OPTIONS: ScrollableSelectOption[] = [
  { value: "", label: "— No assessment —" },
  { value: "a", label: "Alpha", sublabel: "10 questions · pass 70%" },
  { value: "b", label: "Beta", sublabel: "5 questions · pass 60%" },
  { value: "x", label: "Draft", sublabel: "Has no questions yet.", disabled: true, group: "Not available yet" },
];

// The field sits in a clipping container near the bottom of a 768px-high window.
function mount(fieldTop: number, initial = "a") {
  const onChange = vi.fn();
  const host = document.createElement("div");
  host.style.overflow = "hidden";
  document.body.appendChild(host);
  function Harness() {
    const [v, setV] = useState(initial);
    return <ScrollableSelect value={v} onChange={x => { setV(x); onChange(x); }} options={OPTIONS}
                             placeholder="— No assessment —" ariaLabel="Linked assessment" searchable maxListHeight={320} />;
  }
  const root = createRoot(host);
  act(() => root.render(<Harness />));
  const trigger = host.querySelector("button") as HTMLButtonElement;
  trigger.getBoundingClientRect = () => ({ top: fieldTop, bottom: fieldTop + 40, left: 100, right: 500, width: 400, height: 40, x: 100, y: fieldTop, toJSON: () => ({}) });
  const key = (el: Element, k: string) => act(() => { el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); });
  const panel = () => document.querySelector<HTMLDivElement>("body > div[style*='position: fixed']");
  const search = () => panel()?.querySelector("input") as HTMLInputElement;
  return { host, root, trigger, onChange, key, panel, search };
}

describe("ScrollableSelect dropdown", () => {
  it("renders in a portal outside clipping parents, opens upwards near the bottom, marks the selection", () => {
    Object.defineProperty(window, "innerHeight", { value: 768, configurable: true });
    Object.defineProperty(window, "innerWidth", { value: 1366, configurable: true });
    const { host, root, trigger, panel, search } = mount(650);
    act(() => trigger.click());
    const p = panel()!;
    expect(p).not.toBeNull();
    expect(host.contains(p)).toBe(false);                    // portalled to <body>, not inside overflow:hidden
    expect(p.style.bottom).toBe(`${768 - 650 + 4}px`);       // opens upwards
    expect(p.style.top).toBe("");
    expect(p.style.width).toBe("400px");                     // same width/left as the field
    expect(p.style.left).toBe("100px");
    expect(p.firstElementChild?.querySelector("input")).toBe(search()); // search stays at the top
    expect(document.activeElement).toBe(search());
    const selected = p.querySelector('[role="option"][aria-selected="true"]')!;
    expect(selected.textContent).toContain("Alpha");
    expect((selected.querySelector(".ti-check") as HTMLElement).style.visibility).toBe("visible");
    const other = p.querySelectorAll('[role="option"][aria-selected="false"] .ti-check');
    other.forEach(i => expect((i as HTMLElement).style.visibility).toBe("hidden"));
    act(() => root.unmount());
  });

  it("supports keyboard navigation (skipping disabled), Enter, Escape and outside click", () => {
    const { root, trigger, onChange, key, panel, search } = mount(100);
    act(() => trigger.click());
    expect(panel()!.style.top).toBe("144px");               // room below → opens downwards
    key(search(), "ArrowDown");                              // Alpha → Beta
    expect(search().getAttribute("aria-activedescendant")).toBe(panel()!.querySelectorAll('[role="option"]')[2].id);
    key(search(), "ArrowDown");                              // Draft is disabled → stays on Beta
    key(search(), "Enter");
    expect(onChange).toHaveBeenCalledWith("b");
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(trigger);            // focus returns to the field

    act(() => trigger.click());
    key(search(), "Escape");
    expect(panel()).toBeNull();

    act(() => trigger.click());
    act(() => { document.body.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); });
    expect(panel()).toBeNull();
    expect(onChange).toHaveBeenCalledTimes(1);

    key(trigger, "ArrowDown");                               // ArrowDown on the field opens it
    expect(panel()).not.toBeNull();
    act(() => root.unmount());
  });

  it("filters with the search box and keeps a click inside the panel from closing it", () => {
    const { root, trigger, onChange, panel, search } = mount(100, "");
    act(() => trigger.click());
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
      setter.call(search(), "bet");
      search().dispatchEvent(new Event("input", { bubbles: true }));
    });
    const opts = panel()!.querySelectorAll('[role="option"]');
    expect(opts).toHaveLength(1);
    act(() => { search().dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); });
    expect(panel()).not.toBeNull();
    act(() => (opts[0] as HTMLElement).click());
    expect(onChange).toHaveBeenCalledWith("b");
    act(() => root.unmount());
  });
});
