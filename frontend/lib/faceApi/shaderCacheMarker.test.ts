// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { areShadersLikelyCached, clearShaderMarker, markShadersCached } from "./shaderCacheMarker";

const DAY = 24 * 60 * 60 * 1000;

describe("shader cache marker", () => {
  beforeEach(() => { vi.restoreAllMocks(); window.localStorage.clear(); });

  it("says cached only after a completed load in this browser", () => {
    expect(areShadersLikelyCached()).toBe(false);
    markShadersCached();
    expect(areShadersLikelyCached()).toBe(true);
    clearShaderMarker();
    expect(areShadersLikelyCached()).toBe(false);
  });

  it("expires, and does not survive a browser update", () => {
    markShadersCached(1000);
    expect(areShadersLikelyCached(1000 + 6 * DAY)).toBe(true);
    expect(areShadersLikelyCached(1000 + 8 * DAY)).toBe(false);
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("a newer browser");
    expect(areShadersLikelyCached(1000 + DAY)).toBe(false);
  });

  it("unreadable or blocked storage means not cached, never an error", () => {
    window.localStorage.setItem("aira_face_shaders_compiled", "{broken");
    expect(areShadersLikelyCached()).toBe(false);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(() => markShadersCached()).not.toThrow();
  });
});
