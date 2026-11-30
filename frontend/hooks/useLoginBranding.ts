"use client";

// The company identity shown on the sign-in page (name, logo, support email), fetched from the public branding endpoint before anyone
// is signed in. If it cannot load, the neutral fallback name is kept rather than showing a broken or blank screen.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

// Fallback only: this app is single-tenant, so the fetched company_name always wins once it resolves.
const FALLBACK_BRAND_NAME = "Aira HRMS";

interface PublicBranding {
  company_name: string | null;
  logo_url: string | null;
  support_email?: string | null;
}

export interface LoginBranding {
  brandName: string;
  /** null when the company has not uploaded a logo. */
  brandLogo: string | null;
  /** null when the company has not set a support email. */
  supportEmail: string | null;
}

export function useLoginBranding(): LoginBranding {
  // A failed load leaves data null, so the fallback brand shows instead of a broken or blank screen.
  const { data } = useFetch<PublicBranding>(API.companyPublicBranding);
  return {
    brandName: data?.company_name || FALLBACK_BRAND_NAME,
    brandLogo: data?.logo_url || null,
    supportEmail: data?.support_email?.trim() || null,
  };
}
