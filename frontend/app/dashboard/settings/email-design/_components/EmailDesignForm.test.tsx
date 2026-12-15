// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import EmailDesignForm from "./EmailDesignForm"
import { BUILT_IN_DESIGN } from "@/hooks/useEmailDesign"

afterEach(cleanup)

function renderForm(overrides: Partial<React.ComponentProps<typeof EmailDesignForm>> = {}) {
  const handlers = { onChange: vi.fn(), onTemplate: vi.fn(), onSave: vi.fn(), onReset: vi.fn(), onSendTest: vi.fn() }
  render(<EmailDesignForm draft={BUILT_IN_DESIGN} templateOptions={[{ id: 7, label: "Welcome mail" }]} templateId={null} isBusy={false}
    isChanged isValid hasSavedDesign={false} {...handlers} {...overrides} />)
  return handlers
}

describe("EmailDesignForm", () => {
  it("reports a colour change as a patch", () => {
    const props = renderForm()
    fireEvent.change(screen.getByLabelText("Accent colour (#rrggbb)"), { target: { value: "#0f766e" } })
    expect(props.onChange).toHaveBeenCalledWith({ accent_color: "#0f766e" })
  })

  it("explains a colour that is not #rrggbb", () => {
    renderForm({ draft: { ...BUILT_IN_DESIGN, accent_color: "red" }, isValid: false })
    expect(screen.getByText("Use a colour like #4f46e5 (a # and six hex digits).")).toBeTruthy()
  })

  it("cannot save when nothing changed or the draft is invalid, but can still send a test of a valid draft", () => {
    renderForm({ isChanged: false })
    expect((screen.getByRole("button", { name: /Save design/ }) as HTMLButtonElement).disabled).toBe(true)
    cleanup()
    renderForm({ isValid: false })
    expect((screen.getByRole("button", { name: /Save design/ }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole("button", { name: /Send test email to me/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it("saves, sends a test and resets through the buttons", () => {
    const props = renderForm({ hasSavedDesign: true })
    fireEvent.click(screen.getByRole("button", { name: /Save design/ }))
    fireEvent.click(screen.getByRole("button", { name: /Send test email to me/ }))
    fireEvent.click(screen.getByRole("button", { name: /Reset to default/ }))
    expect([props.onSave, props.onSendTest, props.onReset].map(fn => fn.mock.calls.length)).toEqual([1, 1, 1])
  })

  it("picks a real template to preview with, or back to the sample", () => {
    const props = renderForm()
    fireEvent.change(screen.getByLabelText("Preview with"), { target: { value: "7" } })
    expect(props.onTemplate).toHaveBeenCalledWith(7)
    fireEvent.change(screen.getByLabelText("Preview with"), { target: { value: "" } })
    expect(props.onTemplate).toHaveBeenLastCalledWith(null)
  })

  it("limits the footer note and shows how much is used", () => {
    renderForm({ draft: { ...BUILT_IN_DESIGN, footer_note: "Hello" } })
    expect(screen.getByText("5/300")).toBeTruthy()
    expect((screen.getByLabelText("Footer note") as HTMLTextAreaElement).maxLength).toBe(300)
  })
})
