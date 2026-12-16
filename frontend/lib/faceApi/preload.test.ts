// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { START_DELAY_MS, IDLE_CAP_MS, __resetPreloadForTests, scheduleFaceModelPreload } from "./preload";

const loadFaceApiModels = vi.fn(() => Promise.resolve());
const loadDetectionModels = vi.fn(() => Promise.resolve());
let state = "idle";
vi.mock("./loadModels", () => ({
  loadFaceApiModels: () => loadFaceApiModels(),
  loadDetectionModels: () => loadDetectionModels(),
  getModelLoadState: () => state,
}));

const ALL_DELAYS = START_DELAY_MS + IDLE_CAP_MS + 1000;

beforeEach(() => {
  vi.useFakeTimers();
  loadFaceApiModels.mockClear();
  loadDetectionModels.mockClear();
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

  it("background priority loads the small detection models at once (idle), the large one only after the delay", () => {
    scheduleFaceModelPreload("background");
    vi.advanceTimersByTime(IDLE_CAP_MS);
    expect(loadDetectionModels).toHaveBeenCalledTimes(1);
    expect(loadFaceApiModels).not.toHaveBeenCalled();
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });

  it("a soon call still brings the large model forward while only the small ones are loading", () => {
    scheduleFaceModelPreload("background");
    vi.advanceTimersByTime(IDLE_CAP_MS);
    state = "loading"; // the detection step has started
    scheduleFaceModelPreload("soon");
    vi.advanceTimersByTime(1000);
    expect(loadFaceApiModels).toHaveBeenCalledTimes(1);
  });

  it("leaving before the browser is idle cancels the small-model step too", () => {
    const cancel = scheduleFaceModelPreload("background");
    cancel();
    vi.advanceTimersByTime(ALL_DELAYS);
    expect(loadDetectionModels).not.toHaveBeenCalled();
    expect(loadFaceApiModels).not.toHaveBeenCalled();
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
