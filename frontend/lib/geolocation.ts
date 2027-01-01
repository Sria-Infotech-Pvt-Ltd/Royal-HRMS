// One way to read the device's position for a punch, shared by the punch buttons (useClockWidget) and voice
// (useVoiceCommand.helpers). Pure apart from the Geolocation object it is handed, so it is testable without a browser.
//
// Fast path first: a recent cached or network-based fix (accepted when it is accurate to GEO_ACCEPTABLE_ACCURACY_M).
// Only when that fix is missing, too imprecise or slow does it ask for a fresh high-accuracy lock, which can take the full
// timeout on a laptop with no GPS chip. A slow fast path is not waited for: after GEO_HEDGE_MS both run side by side and the
// first usable answer wins, so the longest wait is 11 s instead of 15 s. The server stays the authority: it checks the geofence with the reported
// accuracy (services_geofencing.py) whichever path produced the fix. A permission denial is final - retrying with
// other options cannot change it, so it is surfaced at once.

/** A cached fix younger than this may be reused. */
export const GEO_CACHE_MAX_AGE_MS = 30_000;
export const GEO_FAST_TIMEOUT_MS = 5_000;
export const GEO_PRECISE_TIMEOUT_MS = 10_000;
/** A fast path that has not answered by now gets the precise lock started next to it. */
export const GEO_HEDGE_MS = 1_000;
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
export function acquirePunchPosition(geolocation: Geolocation): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    let preciseStarted = false;
    const startPrecise = () => {
      if (preciseStarted) return;
      preciseStarted = true;
      getPosition(geolocation, { enableHighAccuracy: true, timeout: GEO_PRECISE_TIMEOUT_MS, maximumAge: 0 }).then(resolve, reject);
    };
    const hedge = setTimeout(startPrecise, GEO_HEDGE_MS);
    getPosition(geolocation, { enableHighAccuracy: false, timeout: GEO_FAST_TIMEOUT_MS, maximumAge: GEO_CACHE_MAX_AGE_MS })
      .then(fast => {
        clearTimeout(hedge);
        if (Number.isFinite(fast.coords.accuracy) && fast.coords.accuracy <= GEO_ACCEPTABLE_ACCURACY_M) {
          preciseStarted = true; // done: nothing more to ask for
          resolve(fast);
        } else {
          startPrecise();
        }
      })
      .catch((err: unknown) => {
        clearTimeout(hedge);
        if (isPermissionDenied(err)) reject(err);
        else startPrecise();
      });
  });
}

export function isGeoPermissionDenied(err: unknown): boolean {
  return isPermissionDenied(err);
}
