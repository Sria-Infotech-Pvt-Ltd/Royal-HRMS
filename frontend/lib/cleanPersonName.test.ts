import { describe, expect, it } from "vitest"
import { cleanPersonName } from "./cleanPersonName"

describe("cleanPersonName", () => {
  it("makes every casing of the same name one name", () => {
    for (const messy of ["Durga Prasad", "DURGA PRASAD", "dURGA pRASAD", "DUrga PraSAD", "  durga    prasad  "]) expect(cleanPersonName(messy)).toBe("Durga Prasad")
  })
  it("keeps initials capital", () => {
    expect(cleanPersonName("k ravi kumar")).toBe("K Ravi Kumar")
    expect(cleanPersonName("S.P. balasubrahmanyam")).toBe("S. P. Balasubrahmanyam")
    expect(cleanPersonName("k.ravi")).toBe("K. Ravi")
  })
  it("handles apostrophes, hyphens and Mc", () => {
    expect(cleanPersonName("o'BRIEN")).toBe("O'Brien")
    expect(cleanPersonName("anne-marie")).toBe("Anne-Marie")
    expect(cleanPersonName("MCDONALD")).toBe("McDonald")
  })
  it("keeps particles lower except at the start, and suffixes upper", () => {
    expect(cleanPersonName("MOHAMMED BIN SALMAN")).toBe("Mohammed bin Salman")
    expect(cleanPersonName("van Beethoven")).toBe("Van Beethoven")
    expect(cleanPersonName("john smith iii")).toBe("John Smith III")
  })
  it("leaves scripts without capitals alone and handles empty values", () => {
    expect(cleanPersonName("  దుర్గ   ప్రసాద్ ")).toBe("దుర్గ ప్రసాద్")
    expect(cleanPersonName("")).toBe("")
  })
})
