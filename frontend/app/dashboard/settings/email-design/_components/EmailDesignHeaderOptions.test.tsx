// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { BUILT_IN_DESIGN } from "@/hooks/useEmailDesign"
import EmailDesignHeaderOptions from "./EmailDesignHeaderOptions"

afterEach(cleanup)

describe("EmailDesignHeaderOptions", () => {
  it("shows the current choice as selected", () => {
    render(<EmailDesignHeaderOptions draft={{ ...BUILT_IN_DESIGN, logo_position: "center" }} onChange={vi.fn()} />)
    expect(screen.getByRole("radio", { name: "Centre" }).getAttribute("aria-checked")).toBe("true")
    expect(screen.getByRole("radio", { name: "Left" }).getAttribute("aria-checked")).toBe("false")
  })

  it("reports each change as a patch", () => {
    const onChange = vi.fn()
    render(<EmailDesignHeaderOptions draft={BUILT_IN_DESIGN} onChange={onChange} />)
    fireEvent.click(screen.getByRole("radio", { name: "Right" }))
    fireEvent.click(screen.getByRole("radio", { name: "Large" }))
    fireEvent.click(screen.getByRole("radio", { name: "Dark" }))
    fireEvent.click(screen.getByLabelText("Show the company name next to the logo"))
    fireEvent.click(screen.getByLabelText("Show a line under the header"))
    expect(onChange.mock.calls.map(call => call[0])).toEqual([
      { logo_position: "right" }, { logo_size: "large" }, { header_style: "dark" }, { show_company_name: true }, { show_header_divider: true },
    ])
  })
})
