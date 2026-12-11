// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { useConfirmDialog, type ConfirmOptions } from "./ConfirmDialog";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function mount(opts: ConfirmOptions) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  function Harness() {
    const { confirm, dialog } = useConfirmDialog();
    return <><button id="open" onClick={() => confirm(opts)}>open</button>{dialog}</>;
  }
  const root = createRoot(el);
  act(() => root.render(<Harness />));
  const click = (b: Element | null | undefined) => act(() => { (b as HTMLButtonElement).click(); });
  const buttons = () => Array.from(el.querySelectorAll(".modal-footer button")) as HTMLButtonElement[];
  return { el, root, click, buttons };
}

describe("ConfirmDialog", () => {
  it("shows the record name, cancels without running the action", () => {
    const action = vi.fn();
    const { el, click, buttons, root } = mount({ title: "Delete Course", confirmLabel: "Delete Course", danger: true,
                                                 message: <>Delete <b>Fire Drill</b>?</>, action });
    expect(el.textContent).not.toContain("Delete Course");
    click(el.querySelector("#open"));
    expect(el.textContent).toContain("Delete Course");
    expect(el.textContent).toContain("Fire Drill");
    expect(buttons()[1].className).toContain("btn-danger");
    click(buttons()[0]);                                               // Cancel
    expect(action).not.toHaveBeenCalled();
    expect(el.querySelector(".modal-footer")).toBeNull();
    act(() => root.unmount());
  });

  it("runs the action once, shows a loading state, then closes", async () => {
    let finish: () => void = () => {};
    const action = vi.fn(() => new Promise<void>(r => { finish = r; }));
    const { el, click, buttons, root } = mount({ title: "Remove Material", confirmLabel: "Remove Material", danger: true,
                                                 message: "Remove it?", action });
    click(el.querySelector("#open"));
    click(buttons()[1]);
    click(buttons()[1]);                                               // double click → still one request
    expect(action).toHaveBeenCalledTimes(1);
    expect(el.textContent).toContain("Working…");
    expect(buttons().every(b => b.disabled)).toBe(true);
    await act(async () => { finish(); });
    expect(el.querySelector(".modal-footer")).toBeNull();
    act(() => root.unmount());
  });
});
