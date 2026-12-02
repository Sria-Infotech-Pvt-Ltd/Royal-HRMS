// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { START_DELAY_MS, IDLE_CAP_MS, __resetPreloadForTests, scheduleFaceModelPreload } from "./preload";

const loadFaceApiModels = vi.fn(() => Promise.resolve());
let state = "idle";
vi.mock("./loadModels", () => ({
  loadFaceApiModels: () => loadFaceApiModels(),
  getModelLoadState: () => state,
}));

const ALL_DELAYS = START_DELAY_MS + IDLE_CAP_MS + 1000;

beforeEach(() => {
  vi.useFakeTimers();
  loadFaceApiModels.mockClear();
  state = "idle";
  __resetPreloadForTests();
});
afterEach(() => { vi.useRealTimers(); });

describe("scheduleFaceModelPreload", () => {
  it("background priority waits for the start delay before downloading", () => {
    scheduleFaceModelPreload("background");
    vi.advanceTimersByTime(START_DELAY_MS - 1);
    expect(loadFaceApiModels).not.toHaveBeenCalled();
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });

  it("soon priority skips the start delay", () => {
    scheduleFaceModelPreload("soon");
    vi.advanceTimersByTime(1000);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });

  it("a soon call upgrades a waiting background one instead of scheduling twice", () => {
    scheduleFaceModelPreload("background");
    scheduleFaceModelPreload("soon");
    vi.advanceTimersByTime(1000);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });

  it("several callers share one timer, cancelled only when every caller cancels", () => {
    const cancelA = scheduleFaceModelPreload();
    const cancelB = scheduleFaceModelPreload();
    cancelA();
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);

    __resetPreloadForTests();
    loadFaceApiModels.mockClear();
    const cancelC = scheduleFaceModelPreload();
    const cancelD = scheduleFaceModelPreload();
    cancelC();
    cancelD();
    cancelB(); // a stale cancel from an earlier schedule must not disturb anything
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadFaceApiModels).not.toHaveBeenCalled();
  });

  it("does nothing while the models are already loading or ready", () => {
    for (const current of ["loading", "ready"]) {
      state = current;
      scheduleFaceModelPreload("soon");
      vi.advanceTimersByTime(ALL_DELAYS);
    }
    expect(loadFaceApiModels).not.toHaveBeenCalled();
  });

  it("schedules a fresh attempt after a failed load", () => {
    state = "failed";
    scheduleFaceModelPreload("soon");
    vi.advanceTimersByTime(1000);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });
});
