// Central configuration — reads from environment variables.
// NEXT_PUBLIC_ vars are available on both server and client.
// Non-prefixed vars (JWT_SECRET) are server-only.

// Base URL of the remote backend server
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

// Base path for internal Next.js API routes
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api";

// Store pages of the AIRA mobile app, shown as download badges at the bottom of the sign-in page. Unset (the default) hides the
// badges: there is no published app yet, and a badge must never point at a store page that does not exist.
export const APP_STORE_URL = process.env.NEXT_PUBLIC_APP_STORE_URL ?? "";
export const PLAY_STORE_URL = process.env.NEXT_PUBLIC_PLAY_STORE_URL ?? "";
