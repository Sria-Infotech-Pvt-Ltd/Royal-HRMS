// One way to read the device's position for a punch, shared by the punch buttons (useClockWidget) and voice
// (useVoiceCommand.helpers). Pure apart from the Geolocation object it is handed, so it is testable without a browser.
//
// Fast path first: a recent cached or network-based fix (accepted when it is accurate to GEO_ACCEPTABLE_ACCURACY_M).
// Only when that fix is missing or too imprecise does it ask for a fresh high-accuracy lock, which can take the full
// timeout on a laptop with no GPS chip. The server stays the authority: it checks the geofence with the reported
// accuracy (services_geofencing.py) whichever path produced the fix. A permission denial is final - retrying with
// other options cannot change it, so it is surfaced at once.

/** A cached fix younger than this may be reused. */
export const GEO_CACHE_MAX_AGE_MS = 30_000;
export const GEO_FAST_TIMEOUT_MS = 5_000;
export const GEO_PRECISE_TIMEOUT_MS = 10_000;
/** A fast-path fix is used only if it is at least this accurate (metres). */
export const GEO_ACCEPTABLE_ACCURACY_M = 100;

export const GEO_PERMISSION_DENIED = 1;

function getPosition(geolocation: Geolocation, options: PositionOptions): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => geolocation.getCurrentPosition(resolve, reject, options));
}

function isPermissionDenied(err: unknown): boolean {
  return (err as { code?: number } | null)?.code === GEO_PERMISSION_DENIED;
}

/** The punch position: fast path, then (if needed) a precise lock. Rejects with the GeolocationPositionError. */
export async function acquirePunchPosition(geolocation: Geolocation): Promise<GeolocationPosition> {
  try {
    const fast = await getPosition(geolocation, {
      enableHighAccuracy: false, timeout: GEO_FAST_TIMEOUT_MS, maximumAge: GEO_CACHE_MAX_AGE_MS,
    });
    if (Number.isFinite(fast.coords.accuracy) && fast.coords.accuracy <= GEO_ACCEPTABLE_ACCURACY_M) return fast;
  } catch (err: unknown) {
    if (isPermissionDenied(err)) throw err;
  }
  return getPosition(geolocation, { enableHighAccuracy: true, timeout: GEO_PRECISE_TIMEOUT_MS, maximumAge: 0 });
}

export function isGeoPermissionDenied(err: unknown): boolean {
  return isPermissionDenied(err);
}
