"use client";

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { PRODUCT } from "@/lib/brand";

interface PublicBranding { company_name: string | null; logo_url: string | null }

export interface Branding {
  /** The company that uses the product, from Settings > Company Info; null until it loads or when none is set up. */
  companyName: string | null;
  companyLogo: string | null;
  productName: string;
  productLogo: string;
  /** True only while the very first answer is on its way, so a screen can hold its place instead of flashing the wrong logo. */
  isLoading: boolean;
}

// The last company name and logo that loaded, kept in this browser so the top-left corner shows them at once on the next page load, and still
// shows them if the request fails. Public information only (what the sign-in page already shows). Listed on the cookie policy page.
const BRANDING_CACHE_KEY = "aira_company_branding";

interface RememberedBranding { name: string | null; logo: string | null }

// A logo is only ever an address of a picture: refuse anything else a tampered value might hold.
function isPictureAddress(value: unknown): value is string {
  return typeof value === "string" && /^(https?:\/\/|\/)/.test(value);
}

function readRemembered(): RememberedBranding | null {
  try {
    const raw = localStorage.getItem(BRANDING_CACHE_KEY);
    if (!raw) return null;
    const saved: unknown = JSON.parse(raw);
    if (typeof saved !== "object" || saved === null) return null;
    const { name, logo } = saved as Record<string, unknown>; // narrowed to an object above; each field is checked below
    return { name: typeof name === "string" ? name : null, logo: isPictureAddress(logo) ? logo : null };
  } catch {
    return null; // storage blocked or the value is not JSON
  }
}

function writeRemembered(branding: RememberedBranding): void {
  try { localStorage.setItem(BRANDING_CACHE_KEY, JSON.stringify(branding)); } catch { /* best-effort: the corner just loads from the network next time */ }
}

/** Who is who on the screen: the company's name and logo (white label) and the product's own (AIRA). One cached public request, no sign-in needed.
 *  The last answer is remembered in this browser, so the corner does not wait for (or depend on) the request. */
export function useBranding(): Branding {
  const { data, loading } = useFetch<PublicBranding>(API.companyPublicBranding, { cache: true, asSignedInUser: true });
  // Read after the first render so the server and the browser agree on it (no hydration mismatch).
  const [remembered, setRemembered] = useState<RememberedBranding | null>(null);
  useEffect(() => { setRemembered(readRemembered()); }, []);
  useEffect(() => {
    if (data) writeRemembered({ name: data.company_name, logo: isPictureAddress(data.logo_url) ? data.logo_url : null });
  }, [data]);

  const current: RememberedBranding | null = data ? { name: data.company_name, logo: data.logo_url } : remembered;
  return {
    companyName: current?.name ?? null,
    companyLogo: current?.logo ?? null,
    productName: PRODUCT.name,
    productLogo: PRODUCT.logo,
    isLoading: loading && !current,
  };
}
