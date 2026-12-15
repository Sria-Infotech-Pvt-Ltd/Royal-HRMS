// Pure helpers for /session-check (kept separate so they can be unit-tested).

/** Only same-site paths are followed, so the page can't be used to send a
 *  signed-in user to another website. Anything else falls back to /dashboard. */
export function safeNextPath(raw: string | null | undefined): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/dashboard";
  if (raw.startsWith("/session-check")) return "/dashboard";
  return raw;
}

/** A renewal less than 10 seconds ago that still ended up back here means the
 *  renewed token isn't being stored — stop instead of looping. */
export function shouldStopRetrying(lastAttemptMs: number, nowMs: number): boolean {
  return lastAttemptMs > 0 && nowMs - lastAttemptMs < 10_000;
}
