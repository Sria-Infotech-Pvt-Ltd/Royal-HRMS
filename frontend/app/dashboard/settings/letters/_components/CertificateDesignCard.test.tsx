// @vitest-environment jsdom
// A certificate design: its own fonts, colours, frame, seal and company values, saved as one design.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { PageDesign } from "@/types/letter"
import CertificateDesignCard from "./CertificateDesignCard"

afterEach(cleanup)

const DESIGN: PageDesign = {
  id: "d1", name: "Classic certificate", banner_url: null, background_url: null, banner_height_mm: 28, banner_first_page_only: false, footer_url: null,
  footer_columns: [{ title: "Integrity", lines: [] }], footer_bg: "#0b2a5b", footer_text: "#ffffff", footer_height_mm: 22, font: "serif", font_size: 11,
  margin_side_mm: 34, show_page_number: false, is_default: true, layout: "certificate", accent_color: "#d81b60",
  style: { title_font: "playfair", script_font: "great_vibes", values_font: "josefin", frame: "gold", show_seal: true, show_values: true, inset_top_mm: 34, inset_bottom_mm: 38, inset_side_mm: 40, covers: [], name_area: null },
}

function mount() {
  const onSave = vi.fn()
  render(<CertificateDesignCard design={DESIGN} onSave={onSave} onUseForAll={vi.fn()} onDelete={vi.fn()} onUpload={vi.fn()} onRemoveImage={vi.fn()} />)
  return { onSave }
}

describe("CertificateDesignCard", () => {
  it("saves the chosen frame colour, font and an extra company value", () => {
    const { onSave } = mount()
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Frame and seal colour" })).getByRole("radio", { name: "Royal blue" }))
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Name font" })).getByRole("radio", { name: "Allura" }))
    fireEvent.click(screen.getByText("Add a value"))
    fireEvent.change(screen.getByLabelText("Value 2"), { target: { value: "Trust" } })
    fireEvent.click(screen.getByText("Save"))
    const saved = onSave.mock.calls[0][0] as PageDesign
    expect(saved.style.frame).toBe("royal")
    expect(saved.style.script_font).toBe("allura")
    expect(saved.footer_columns.map(column => column.title)).toEqual(["Integrity", "Trust"])
  })

  it("does not offer letter-only settings such as the footer colour or page numbers", () => {
    mount()
    expect(screen.queryByText("Footer colour")).toBeNull()
    expect(screen.queryByText("Show page numbers")).toBeNull()
  })
})
