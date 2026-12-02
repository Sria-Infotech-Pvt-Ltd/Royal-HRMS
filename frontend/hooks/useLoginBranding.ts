"use client";

// The company identity shown on the sign-in page (name, logo, support email), fetched from the public branding endpoint before anyone
// is signed in. If it cannot load, the neutral fallback name is kept rather than showing a broken or blank screen.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

// Fallback only: this app is single-tenant, so the fetched company_name always wins once it resolves.
const FALLBACK_BRAND_NAME = "Aira HRMS";

interface PublicBranding {
  company_name: string | null;
  trade_name?: string | null;
  logo_url: string | null;
  support_email?: string | null;
  it_support_email?: string | null;
}

export interface LoginBranding {
  brandName: string;
  /** The short name people use (Company Info > Trade name, e.g. "SRIA"), or null: it names the portal ("SRIA Employee Portal"). */
  portalName: string | null;
  /** null when the company has not uploaded a logo. */
  brandLogo: string | null;
  /** "Contact HR" on the sign-in page; null when not set in Company Info. */
  supportEmail: string | null;
  /** "IT Support" on the sign-in page; null when not set in Company Info. */
  itSupportEmail: string | null;
}

/** Only an https logo is shown: on this public page a logo on any other scheme or a plain-http host would leak or mix content. */
function safeLogoUrl(url: string | null | undefined): string | null {
  return url && url.startsWith("https://") ? url : null;
}

export function useLoginBranding(): LoginBranding {
  // A failed load leaves data null, so the fallback brand shows instead of a broken or blank screen.
  const { data } = useFetch<PublicBranding>(API.companyPublicBranding);
  return {
    brandName: data?.company_name || FALLBACK_BRAND_NAME,
    portalName: data?.trade_name?.trim() || null,
    brandLogo: safeLogoUrl(data?.logo_url),
    supportEmail: data?.support_email?.trim() || null,
    itSupportEmail: data?.it_support_email?.trim() || null,
  };
}
