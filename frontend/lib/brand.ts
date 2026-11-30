// Two different names, on purpose. AIRA is the PRODUCT (the software): its name and mark never change and live in the code.
// The COMPANY (the organisation that uses it, e.g. Sria Infotech) is the workspace identity: its name and logo come from Settings > Company Info.
// Rule used everywhere: where a person sees their own company (top-left corner, sign-in page, onboarding, emails, letters) it is the company's
// logo; where the screen says which software this is (browser tab, footer "Powered by AIRA") it is the AIRA mark. No company logo yet: AIRA's.
// The tagline is part of the product's wordmark (like its name), so it is not translated.
export const PRODUCT = {
  name: "AIRA", logo: "/logo-icon.png", tagline: "Your AI Resource Assistant",
  // What the product covers, shown under the wordmark on the Workforce dashboard banner.
  areas: ["HR", "People", "Operations", "Workplace"],
} as const;

// The company that MAKES AIRA (not the company using it): the copyright holder and the publisher of the legal pages linked from the
// footer. It belongs to the product like its name, so it lives here; the customer company's name always comes from Company Info.
// Privacy, Cookie and Security pages are AIRA's own (they describe this app); DPA, SLA and Sub-processor documents are not published
// yet: add them here when they are.
export const VENDOR = {
  name: "Sria Infotech Pvt Ltd",
  termsUrl: "https://www.sriainfotech.com/terms-and-conditions/",
} as const;
