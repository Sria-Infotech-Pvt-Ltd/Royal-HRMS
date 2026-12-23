"use client";

// The signed-in person's own profile photo link (null when they have none). Same request the top bar's profile menu makes, and it is
// cached, so a screen that shows the person's own avatar costs no extra call.

import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";

export function useOwnPhoto(): string | null {
  const { data } = useFetch<{ profile_photo_url: string | null }>(API.employees.me, { cache: true, asSignedInUser: true });
  return data?.profile_photo_url ?? null;
}
