// @vitest-environment jsdom
// Esc in dialogs: only the top one closes, and it does what is right now, not what was right when the dialog opened.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Modal from "@/components/Modal";
import RefModal from "@/components/employees/RefModal";

afterEach(cleanup);
const pressEscape = () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });

describe("Esc in a dialog", () => {
  it("closes only the form that is open on top of another one", () => {
    const closeOuter = vi.fn();
    const closeInner = vi.fn();
    function Page() {
      const [isOpen, setIsOpen] = useState(false);
      return (
        <Modal title="Edit record" onClose={closeOuter}>
          <button type="button" onClick={() => setIsOpen(true)}>Change position</button>
          {isOpen && <RefModal title="Change" accent="position" onClose={closeInner} actions={null}><input aria-label="reason" /></RefModal>}
        </Modal>
      );
    }
    render(<Page />);
    fireEvent.click(screen.getByRole("button", { name: "Change position" }));
    pressEscape();
    expect(closeInner).toHaveBeenCalledTimes(1);
    expect(closeOuter).not.toHaveBeenCalled();
  });

  it("uses what closing means now: ask first once something was typed", () => {
    const closed = vi.fn();
    const asked = vi.fn();
    function Form() {
      const [text, setText] = useState("");
      return <Modal title="Edit record" onClose={() => (text ? asked() : closed())}><input aria-label="name" value={text} onChange={event => setText(event.target.value)} /></Modal>;
    }
    render(<Form />);
    fireEvent.change(screen.getByLabelText("name"), { target: { value: "typed" } });
    pressEscape();
    expect(asked).toHaveBeenCalledTimes(1);
    expect(closed).not.toHaveBeenCalled();
  });

  it("does nothing while closing is switched off", () => {
    const close = vi.fn();
    const { rerender } = render(<Modal title="Edit record" onClose={close}>text</Modal>);
    rerender(<Modal title="Edit record" onClose={close} closeDisabled>text</Modal>);
    pressEscape();
    expect(close).not.toHaveBeenCalled();
  });
});
