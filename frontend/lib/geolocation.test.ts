import { describe, expect, it, vi } from "vitest";
import { GEO_ACCEPTABLE_ACCURACY_M, acquirePunchPosition, isGeoPermissionDenied } from "./geolocation";

type Answer = { accuracy: number } | { code: number };

/** A fake Geolocation answering each call in turn; records the options it was asked with. */
function fakeGeolocation(...answers: Answer[]) {
  const calls: PositionOptions[] = [];
  const geolocation = {
    getCurrentPosition: vi.fn((ok: PositionCallback, fail: PositionErrorCallback, options: PositionOptions) => {
      calls.push(options);
      const answer = answers[calls.length - 1];
      if ("code" in answer) fail({ code: answer.code, message: "x" } as GeolocationPositionError); // only `code` is read
      else ok({ coords: { latitude: 17.4, longitude: 78.4, accuracy: answer.accuracy } } as GeolocationPosition); // only coords is read
    }),
  } as unknown as Geolocation;
  return { geolocation, calls };
}

describe("acquirePunchPosition", () => {
  it("uses a quick cached / network fix when it is accurate enough", async () => {
    const { geolocation, calls } = fakeGeolocation({ accuracy: 40 });
    const pos = await acquirePunchPosition(geolocation);
    expect(pos.coords.accuracy).toBe(40);
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ enableHighAccuracy: false, maximumAge: 30_000 });
  });

  it("asks for a fresh high-accuracy lock when the quick fix is too imprecise", async () => {
    const { geolocation, calls } = fakeGeolocation({ accuracy: GEO_ACCEPTABLE_ACCURACY_M + 1 }, { accuracy: 12 });
    const pos = await acquirePunchPosition(geolocation);
    expect(pos.coords.accuracy).toBe(12);
    expect(calls[1]).toMatchObject({ enableHighAccuracy: true, maximumAge: 0 });
  });

  it("falls back to the precise lock when the quick one times out or is unavailable", async () => {
    const { geolocation, calls } = fakeGeolocation({ code: 3 }, { accuracy: 20 });
    await expect(acquirePunchPosition(geolocation)).resolves.toBeTruthy();
    expect(calls).toHaveLength(2);
  });

  it("stops at once on a permission denial (retrying cannot help)", async () => {
    const { geolocation, calls } = fakeGeolocation({ code: 1 }, { accuracy: 20 });
    const err = await acquirePunchPosition(geolocation).then(() => null, (e: unknown) => e);
    expect(isGeoPermissionDenied(err)).toBe(true);
    expect(calls).toHaveLength(1);
  });

  it("passes on the precise lock's own error", async () => {
    const { geolocation } = fakeGeolocation({ code: 2 }, { code: 3 });
    const err = await acquirePunchPosition(geolocation).then(() => null, (e: unknown) => e);
    expect((err as { code: number }).code).toBe(3);
    expect(isGeoPermissionDenied(err)).toBe(false);
  });
});
