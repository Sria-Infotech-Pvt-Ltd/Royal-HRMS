interface AddressParts {
  address?: string | null
  city?: string | null
  state?: string | null
  pin_code?: string | null
}

/**
 * The company's registered office on one line, as the footer of every email prints it (same rule as the backend's
 * registered_office_address): address, city, state and PIN, split at commas so a place typed into two fields appears once.
 */
export function registeredOfficeAddress(company: AddressParts | null | undefined): string {
  if (!company) return ""
  const seen = new Set<string>()
  const parts: string[] = []
  for (const field of [company.address, company.city, company.state, company.pin_code]) {
    for (const token of (field ?? "").split(",")) {
      const text = token.trim()
      if (text && !seen.has(text.toLowerCase())) {
        seen.add(text.toLowerCase())
        parts.push(text)
      }
    }
  }
  return parts.join(", ")
}
